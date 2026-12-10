"""Motor "calidad" de Lepton Supress: DeepFilterNet3 en streaming real (cuadros de 10 ms).

Cómo funciona (resumen simple):
- El paquete oficial `deepfilternet` trae el modelo DeepFilterNet3 en PyTorch, pero su función
  `enhance()` procesa un archivo entero de una vez.
- La librería nativa oficial `deepfilterlib` (libdf) trae el STFT/ISTFT con estado: se le puede
  pasar de a un cuadro de 480 muestras y recuerda lo anterior.
- Acá se arma el paso "cuadro por cuadro" de la red usando las MISMAS capas y pesos del modelo
  oficial, guardando el estado necesario entre llamadas:
    * estado de las 3 GRU (la "memoria" de la red),
    * los últimos cuadros que necesitan las convoluciones (3 de entrada, 5 para df_convp),
    * los últimos 5 espectros para el "deep filter" (usa 2 cuadros pasados y 2 futuros),
    * las medias móviles de normalización de las features.
- El modelo mira 2 cuadros "hacia adelante". En vivo eso significa que la salida sale 20 ms más
  tarde; sumado al retardo propio del STFT (10 ms) da 30 ms entre entrada y salida.

Este archivo es la versión de la app del prototipo ya medido (misma cuenta, mismos pesos).
Importar este módulo NO carga torch: torch y el modelo se cargan recién al crear el motor.
"""
import os
import time
import warnings
from collections import deque

import numpy as np

from ..contrato import FRAME, SAMPLE_RATE

AQUI = os.path.dirname(os.path.abspath(__file__))
CARPETA_MODELO = os.path.join(AQUI, "modelos", "DeepFilterNet3")

# Valores iniciales de las normalizaciones, copiados del código oficial de libDF
# (libDF/src/lib.rs v0.5.6: MEAN_NORM_INIT = [-60, -90], UNIT_NORM_INIT = [0.001, 0.0001]).
_MEAN_NORM_INIT = (-60.0, -90.0)
_UNIT_NORM_INIT = (0.001, 0.0001)


def _preparar_torch(hilos):
    """Importa torch y lo deja en `hilos` hilos (medido: con 1 hilo anda mejor que con 4)."""
    import torch

    torch.set_num_threads(hilos)
    try:
        # Solo se puede fijar una vez por proceso y antes de usar torch en paralelo.
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass
    return torch


def _importar_df():
    """Importa el paquete deepfilternet silenciando un aviso de torchaudio sobre un import viejo
    que hace el paquete. (El mensaje "fatal: not a git repository" se evita al iniciar el modelo
    con log_level="NONE": así el paquete no consulta a git.)"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        from df.enhance import init_df
        from df.model import ModelParams
        from df.utils import get_norm_alpha
        import libdf
    return init_df, ModelParams, get_norm_alpha, libdf


class MotorDeepFilter:
    """Saca ruido y música con DeepFilterNet3. Alrededor de 3,5 ms por cuadro con 1 hilo."""

    sample_rate = SAMPLE_RATE
    frame = FRAME

    def __init__(self, carpeta_modelo=None, hilos=1):
        t0 = time.perf_counter()
        torch = _preparar_torch(hilos)
        self._torch = torch
        init_df, ModelParams, get_norm_alpha, libdf = _importar_df()

        self._libdf = libdf
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            # log_level="NONE": el paquete no conecta su registro de mensajes a la consola.
            # Importante para la app sin consola (pythonw.exe): ahí sys.stdout/sys.stderr son None
            # y con cualquier otro nivel el paquete falla al iniciar ("Cannot log to objects of
            # type 'NoneType'"). Con "NONE" además no consulta a git (no sale el mensaje
            # "fatal: not a git repository").
            modelo, df_state, _ = init_df(
                carpeta_modelo or CARPETA_MODELO, post_filter=False, log_level="NONE", log_file=None
            )
        modelo = modelo.to("cpu").eval()
        p = ModelParams()
        if p.sr != self.sample_rate or p.hop_size != self.frame:
            raise RuntimeError("El modelo DeepFilterNet no es de 48 kHz con cuadros de 10 ms.")

        self._modelo = modelo
        self._df = df_state
        self._alpha = np.float32(get_norm_alpha(False))
        self._erb_anchos = df_state.erb_widths()
        self._nb_erb = p.nb_erb                    # 32 bandas ERB
        self._nb_df = p.nb_df                      # 96 bins con deep filter
        self._orden = p.df_order                   # 5 cuadros
        self._df_lookahead = p.df_lookahead        # 2 cuadros
        self._conv_lookahead = p.conv_lookahead    # 2 cuadros
        self._kt_conv0 = p.conv_kernel_inp[0]      # 3 cuadros
        self._kt_dfp = p.df_pathway_kernel_size_t  # 5 cuadros
        if self._conv_lookahead != self._df_lookahead:
            raise RuntimeError("Configuración de DeepFilterNet no soportada por el paso a paso.")

        enc, dd = modelo.enc, modelo.df_dec
        self._erb_conv0 = self._sin_relleno(enc.erb_conv0)
        self._df_conv0 = self._sin_relleno(enc.df_conv0)
        self._df_convp = self._sin_relleno(dd.df_convp)

        # Latencia algorítmica real: retardo del STFT/ISTFT + cuadros que mira hacia adelante.
        self.retardo_muestras = (p.fft_size - p.hop_size) + self._conv_lookahead * p.hop_size
        self.latencia_ms = 1000.0 * self.retardo_muestras / self.sample_rate

        self.reiniciar()
        self.arranque_s = time.perf_counter() - t0

    def _sin_relleno(self, modulo):
        """Devuelve la capa sin el relleno de ceros temporal del principio.

        En el modelo oficial cada convolución "causal" agrega ceros al principio del tiempo.
        En streaming le pasamos la ventana exacta de cuadros pasados, así que el relleno sobra.
        """
        torch = self._torch
        if isinstance(modulo[0], torch.nn.ConstantPad2d):
            return torch.nn.Sequential(*list(modulo)[1:])
        return modulo

    def reiniciar(self):
        """Borra todo el estado interno (como si empezara una llamada nueva)."""
        torch = self._torch
        self._df.reset()  # buffers del STFT/ISTFT
        self._estado_erb = np.linspace(*_MEAN_NORM_INIT, self._nb_erb, dtype=np.float32)
        self._estado_unit = np.linspace(*_UNIT_NORM_INIT, self._nb_df, dtype=np.float32)
        self._h_enc = None
        self._h_erb = None
        self._h_df = None
        self._n = 0  # cuántos cuadros entraron
        # Ventanas de cuadros pasados (arrancan en cero, igual que el relleno del modelo oficial)
        self._ventana_erb = torch.zeros(1, 1, self._kt_conv0, self._nb_erb)
        self._ventana_spec = torch.zeros(1, 2, self._kt_conv0, self._nb_df)
        self._hist_c0 = None  # se crea al primer uso (depende de los canales)
        # Espectros crudos de los últimos cuadros, para el deep filter
        n_espectros = self._conv_lookahead + (self._orden - 1 - self._df_lookahead) + 1
        self._espectros = deque(
            [np.zeros(self._df.fft_size() // 2 + 1, np.complex64) for _ in range(n_espectros)],
            maxlen=n_espectros,
        )

    def procesar(self, cuadro):
        """Recibe 480 muestras float32 y devuelve 480 muestras limpias (con 30 ms de retardo)."""
        with self._torch.inference_mode():
            return self._procesar(cuadro)

    def _procesar(self, cuadro):
        torch = self._torch
        x = np.ascontiguousarray(cuadro, dtype=np.float32).reshape(1, self.frame)

        # 1) STFT con estado: un cuadro de espectro [1, 1, 481]
        espec = self._df.analysis(x, reset=False)
        espec_t = espec[0, 0]
        self._espectros.append(espec_t.astype(np.complex64))

        # 2) Features normalizadas (misma cuenta que libDF)
        erb = self._libdf.erb(espec, self._erb_anchos, True)[0, 0].astype(np.float32)
        a = self._alpha
        self._estado_erb = erb * (1 - a) + self._estado_erb * a
        feat_erb = (erb - self._estado_erb) / np.float32(40.0)
        baja = espec_t[: self._nb_df]
        self._estado_unit = np.abs(baja).astype(np.float32) * (1 - a) + self._estado_unit * a
        feat_spec = baja / np.sqrt(self._estado_unit)

        n = self._n
        self._n += 1
        # Mientras se llena el "colchón" de 2 cuadros hacia adelante, la salida es silencio.
        if n < self._conv_lookahead:
            return np.zeros(self.frame, np.float32)

        # 3) Correr la red para el cuadro t = n - 2 usando las ventanas de cuadros pasados
        self._ventana_erb = torch.roll(self._ventana_erb, -1, dims=2)
        self._ventana_erb[0, 0, -1] = torch.from_numpy(feat_erb)
        self._ventana_spec = torch.roll(self._ventana_spec, -1, dims=2)
        self._ventana_spec[0, 0, -1] = torch.from_numpy(feat_spec.real.astype(np.float32))
        self._ventana_spec[0, 1, -1] = torch.from_numpy(feat_spec.imag.astype(np.float32))

        m = self._modelo
        enc, ed, dd = m.enc, m.erb_dec, m.df_dec
        # Codificador
        e0 = self._erb_conv0(self._ventana_erb)
        e1 = enc.erb_conv1(e0)
        e2 = enc.erb_conv2(e1)
        e3 = enc.erb_conv3(e2)
        c0 = self._df_conv0(self._ventana_spec)
        c1 = enc.df_conv1(c0)
        cemb = enc.df_fc_emb(c1.permute(0, 2, 3, 1).flatten(2))
        emb = enc.combine(e3.permute(0, 2, 3, 1).flatten(2), cemb)
        emb, self._h_enc = enc.emb_gru(emb, self._h_enc)

        # Decodificador de la máscara ERB
        b, _, t, f8 = e3.shape
        emb_e, self._h_erb = ed.emb_gru(emb, self._h_erb)
        emb_e = emb_e.view(b, t, f8, -1).permute(0, 3, 1, 2)
        d3 = ed.convt3(ed.conv3p(e3) + emb_e)
        d2 = ed.convt2(ed.conv2p(e2) + d3)
        d1 = ed.convt1(ed.conv1p(e1) + d2)
        mascara = ed.conv0_out(ed.conv0p(e0) + d1)  # [1, 1, 1, 32]

        # Decodificador de coeficientes del deep filter
        if self._hist_c0 is None:
            self._hist_c0 = torch.zeros(1, c0.shape[1], self._kt_dfp, c0.shape[3])
        self._hist_c0 = torch.roll(self._hist_c0, -1, dims=2)
        self._hist_c0[:, :, -1:] = c0
        c, self._h_df = dd.df_gru(emb, self._h_df)
        if dd.df_skip is not None:
            c = c + dd.df_skip(emb)
        cp = self._df_convp(self._hist_c0).permute(0, 2, 3, 1)
        c = dd.df_out(c).view(1, 1, dd.df_bins, dd.df_out_ch) + cp
        coefs = m.df_out_transform(c)
        coefs = torch.view_as_complex(coefs.contiguous())[0, :, 0].numpy()  # [orden, 96]

        # 4) Aplicar máscara y deep filter al espectro del cuadro t (2 cuadros atrás)
        espectros = np.stack(self._espectros)
        centro = self._orden - 1 - self._df_lookahead
        g = (mascara[0, 0].matmul(m.mask.erb_inv_fb))[0].numpy()  # ganancia por bin [481]
        salida = espectros[centro] * g
        salida[: self._nb_df] = np.einsum("nf,nf->f", espectros[:, : self._nb_df], coefs)

        # 5) ISTFT con estado
        y = self._df.synthesis(salida.astype(np.complex64).reshape(1, 1, -1), reset=False)
        y = y[0].astype(np.float32)
        np.clip(y, -1.0, 1.0, out=y)
        return y
