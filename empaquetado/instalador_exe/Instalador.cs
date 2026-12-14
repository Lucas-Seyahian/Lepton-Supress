// Instalador de Lepton Supress en un solo .exe (se compila con el csc.exe de .NET Framework 4,
// que ya viene con Windows; ver armar.py). C# 5: sin $"", sin ?., sin nameof.
//
// El .exe es este programa + un zip pegado al final ("carga"):
//     [programa][LeptonSupress.zip][8 bytes: largo del zip][8 bytes: "LEPTONZ1"]
// Pasos: 1) descomprime la carga en %TEMP% con barra de progreso; 2) corre el instalar.ps1 de
// siempre (copia a %LOCALAPPDATA%\Programs\LeptonSupress, accesos directos, inicio automático con
// Windows; sin administrador); 3) VB-CABLE (micrófono virtual), con el ayudante instalado en
// <instalación>\admin\LeptonSupressAdmin.exe:
//    - si falta: pantalla propia con el origen y la frase de donationware, verifica SHA-256 y firma,
//      y abre el ayudante con permiso de administrador UNA vez: él verifica de nuevo, abre el
//      instalador OFICIAL a la vista y enseguida le pone al micrófono el nombre «Lepton Supress»;
//    - si ya está con el nombre de fábrica: renombra sin preguntar (primero sin cartel de
//      administrador; solo si Windows lo niega, con cartel);
//    - si el nombre no se pudo cambiar: pantalla con los pasos a mano (plan B);
// 4) pantalla final (abrir la app / reiniciar).
//
// Modo de prueba sin ventanas: --auto (ver Opciones). Nunca reinicia en --auto.
//
// Modo actualización: --actualizar (lo usa la app cuando la persona toca "Actualizar ahora"; ver
// lepton_supress\actualizaciones.py). Muestra la misma ventana con el progreso, cierra la app abierta
// (instalar.ps1 le pide --salir), instala encima manteniendo la configuración y las marcas de la
// instalación, NO pregunta nada que no haga falta, NO ofrece ni toca VB-CABLE ni el nombre del
// micrófono virtual, vuelve a abrir Lepton Supress y termina con un mensaje corto. Sin administrador.
// Si en la carpeta de destino no hay una instalación de Lepton Supress, no hace nada y lo dice.
//
// Versión: VersionLepton.Texto NO está en este archivo. La genera armar.py al compilar (un .cs chico en la
// carpeta temporal, con la versión de lepton_supress\version.py y las propiedades del .exe), así que este
// archivo solo compila junto con ese.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace LeptonSupressInstalador
{
    // ------------------------------------------------------------------------------------
    // Opciones (línea de comandos). Las de prueba no aparecen en ningún texto para el usuario.
    // ------------------------------------------------------------------------------------
    class Opciones
    {
        public bool Auto;                 // sin ventanas (pruebas)
        public string Destino, Escritorio, Menu, Log, Carga;
        public string SimularAudio;       // archivo clave=valor en vez de leer Windows
        public string Admin;              // otro ayudante de administrador (pruebas): no se eleva
        public string AdminArgs = "";     // parámetros extra para ese ayudante (pruebas)
        public bool SimularUacCancelado;
        public bool SimularCanceladoAlActualizar;   // pruebas: como si cerraran la ventana mientras actualiza
        public string RespCable = "si", RespForzarCierre = "no", RespAbrir = "no";
        public string PaqueteCable;       // otro zip de VB-CABLE (pruebas)
        public bool SoloCable;            // pruebas: saltea descomprimir e instalar la app
        public bool Actualizar;           // modo actualización (lo usa la app; ver arriba)

        public static Opciones Leer(string[] a)
        {
            var o = new Opciones();
            for (int i = 0; i < a.Length; i++)
            {
                string k = a[i].ToLowerInvariant();
                Func<string> sig = () => (i + 1 < a.Length) ? a[++i] : "";
                if (k == "--auto") o.Auto = true;
                else if (k == "--destino") o.Destino = sig();
                else if (k == "--escritorio") o.Escritorio = sig();
                else if (k == "--menu") o.Menu = sig();
                else if (k == "--log") o.Log = sig();
                else if (k == "--carga") o.Carga = sig();
                else if (k == "--simular-audio") o.SimularAudio = sig();
                else if (k == "--admin") o.Admin = sig();
                else if (k == "--admin-args") o.AdminArgs = sig();
                else if (k == "--paquete-cable") o.PaqueteCable = sig();
                else if (k == "--simular-uac-cancelado") o.SimularUacCancelado = true;
                else if (k == "--simular-cancelado-al-actualizar") o.SimularCanceladoAlActualizar = true;
                else if (k == "--solo-cable") o.SoloCable = true;
                else if (k == "--actualizar") o.Actualizar = true;
                else if (k == "--instalar-cable") o.RespCable = sig();
                else if (k == "--forzar-cierre") o.RespForzarCierre = sig();
                else if (k == "--abrir") o.RespAbrir = sig();
            }
            return o;
        }
    }

    // ------------------------------------------------------------------------------------
    // Interfaz con el usuario: ventanas (Pantalla) o automática (pruebas).
    // ------------------------------------------------------------------------------------
    interface IUi
    {
        void Progreso(string texto, int porcentaje);   // porcentaje < 0: barra "en movimiento"
        // Muestra un texto y botones; devuelve el índice elegido (-1 si cerró la ventana).
        int Elegir(string titulo, string texto, string[] botones, string casilla, bool casillaInicial,
                   out bool casillaMarcada, bool destacado);
    }

    class UiAuto : IUi
    {
        readonly Opciones o; readonly Registro log;
        public UiAuto(Opciones o, Registro log) { this.o = o; this.log = log; }
        public void Progreso(string texto, int p) { log.Linea("PROGRESO " + p + "% " + texto); }
        public int Elegir(string titulo, string texto, string[] botones, string casilla, bool ini,
                          out bool marcada, bool destacado)
        {
            log.Linea("PANTALLA [" + titulo + "]" + (destacado ? " (DESTACADA)" : "") + "\n" + texto +
                      "\n  BOTONES: " + string.Join(" | ", botones) + (casilla != null ? "\n  CASILLA: " + casilla : ""));
            marcada = ini;
            int r = 0;
            if (titulo == Textos.TituloCable) r = (o.RespCable == "si") ? 0 : 1;
            else if (titulo == Textos.TituloForzar) r = (o.RespForzarCierre == "si") ? 0 : 1;
            else if (titulo == Textos.TituloPredeterminados) r = 1;          // "Listo, sigo"
            else if (titulo == Textos.TituloNombre) r = 1;                   // "Seguir" (nunca abre Configuración en pruebas)
            else if (titulo == Textos.TituloFinal)
            {
                // Nunca reinicia en pruebas: elige "Más tarde" / "Cerrar".
                r = botones.Length - 1;
                marcada = (o.RespAbrir == "si");
                if (botones.Length == 2 && botones[0] == Textos.BotonAbrir) r = (o.RespAbrir == "si") ? 0 : 1;
            }
            log.Linea("  RESPUESTA: " + (r >= 0 ? botones[r] : "(cerró)") + (casilla != null ? " / casilla=" + marcada : ""));
            return r;
        }
    }

    class Registro
    {
        readonly string ruta; readonly object cand = new object();
        public Registro(string ruta) { this.ruta = ruta; }
        public void Linea(string s)
        {
            lock (cand)
            {
                try { File.AppendAllText(ruta, DateTime.Now.ToString("HH:mm:ss") + " " + s + Environment.NewLine, Encoding.UTF8); }
                catch { }
            }
        }
        public string Ruta { get { return ruta; } }
    }

    // ------------------------------------------------------------------------------------
    // Textos (español rioplatense simple)
    // ------------------------------------------------------------------------------------
    static class Textos
    {
        public const string App = "Lepton Supress";
        public const string TituloCable = "Micrófono virtual VB-CABLE";
        public const string TituloForzar = "Lepton Supress está abierta";
        public const string TituloPredeterminados = "Revisá tus auriculares";
        public const string TituloNombre = "Nombre del micrófono virtual";
        public const string TituloFinal = "Listo";
        public const string TituloError = "No se pudo instalar";
        public const string TituloActualizado = "Actualización lista";
        public const string TituloErrorActualizar = "No se pudo actualizar";
        public const string BotonAbrir = "Abrir Lepton Supress ahora";
        // CONTACTO DE SOPORTE: es el ÚNICO lugar donde se escribe. Lo usan las pantallas de este
        // instalador ("...preguntale a <Soporte>.", "...mandale a <Soporte> el archivo: ...") y armar.py
        // lo copia al "LEEME - Instalación.txt". Tiene que leerse bien después de "a", por ejemplo:
        //   "Juan Pérez (soporte@empresa.com, WhatsApp 11 5555-5555)"
        // Después de cambiarlo: armar.py + pruebas, y recopiar el .exe a la carpeta de entrega.
        public const string Soporte = "la persona que te pasó el instalador";
        public const string Donationware =
            "VB-CABLE es un producto de VB-Audio (origen: www.vb-cable.com).\n" +
            "\"VB-CABLE is a donationware, all participations are welcome.\"\n" +
            "(VB-CABLE es \"donationware\": se usa gratis y su autor agradece las donaciones.)\n" +
            "Licencia: https://vb-audio.com/Services/licensing.htm";
    }

    // ------------------------------------------------------------------------------------
    // Audio de Windows (Core Audio, API documentada): ¿está el cable? ¿cuáles son los predeterminados?
    // ------------------------------------------------------------------------------------
    class EstadoAudio
    {
        public bool Cable;                 // hay un micrófono de "VB-Audio Virtual Cable" (con cualquier nombre)
        public bool NombreDeFabrica;       // ...y se sigue llamando "CABLE Output"
        public bool NombreLepton;          // ...o ya se llama "Lepton Supress"
        public string Salida = "", Microfono = "";
        public override string ToString()
        {
            return "cable=" + (Cable ? "si" : "no") + ", nombre_de_fabrica=" + (NombreDeFabrica ? "si" : "no") +
                   ", nombre_lepton=" + (NombreLepton ? "si" : "no") +
                   ", salida='" + Salida + "', microfono='" + Microfono + "'";
        }
    }

    static class Audio
    {
        [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumerator { }

        [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IMMDeviceEnumerator
        {
            [PreserveSig] int EnumAudioEndpoints(int dataFlow, int stateMask, out IMMDeviceCollection devices);
            [PreserveSig] int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice device);
        }

        [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IMMDeviceCollection
        {
            [PreserveSig] int GetCount(out int count);
            [PreserveSig] int Item(int index, out IMMDevice device);
        }

        [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IMMDevice
        {
            [PreserveSig] int Activate(ref Guid iid, int clsCtx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o);
            [PreserveSig] int OpenPropertyStore(int access, out IPropertyStore props);
        }

        [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IPropertyStore
        {
            [PreserveSig] int GetCount(out int c);
            [PreserveSig] int GetAt(int i, out PropKey k);
            [PreserveSig] int GetValue(ref PropKey k, out PropVariant v);
        }

        [StructLayout(LayoutKind.Sequential)] struct PropKey { public Guid fmtid; public int pid; }
        [StructLayout(LayoutKind.Explicit)] struct PropVariant
        {
            [FieldOffset(0)] public ushort vt;
            [FieldOffset(8)] public IntPtr p;
            [FieldOffset(16)] public IntPtr p2;
        }
        [DllImport("ole32.dll")] static extern int PropVariantClear(ref PropVariant v);

        const int eRender = 0, eCapture = 1, eConsole = 0;
        const int ACTIVO_O_DESACTIVADO = 0x1 | 0x2;

        static string Nombre(IMMDevice d)
        {
            IPropertyStore ps;
            if (d.OpenPropertyStore(0, out ps) != 0 || ps == null) return "";
            var k = new PropKey { fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"), pid = 14 };  // PKEY_Device_FriendlyName
            PropVariant v;
            if (ps.GetValue(ref k, out v) != 0) return "";
            string s = (v.vt == 31) ? Marshal.PtrToStringUni(v.p) : "";
            PropVariantClear(ref v);
            return s ?? "";
        }

        static string Predeterminado(IMMDeviceEnumerator en, int flujo)
        {
            IMMDevice d;
            return (en.GetDefaultAudioEndpoint(flujo, eConsole, out d) == 0 && d != null) ? Nombre(d) : "";
        }

        public static EstadoAudio Leer(Opciones o)
        {
            var e = new EstadoAudio();
            if (o.SimularAudio != null)
            {
                foreach (var l in File.ReadAllLines(o.SimularAudio, Encoding.UTF8))
                {
                    int i = l.IndexOf('='); if (i < 0) continue;
                    string k = l.Substring(0, i).Trim(), v = l.Substring(i + 1).Trim();
                    if (k == "cable") e.Cable = (v == "si");
                    else if (k == "nombre_de_fabrica") e.NombreDeFabrica = (v == "si");
                    else if (k == "nombre_lepton") e.NombreLepton = (v == "si");
                    else if (k == "salida") e.Salida = v;
                    else if (k == "microfono") e.Microfono = v;
                }
                return e;
            }
            var en = (IMMDeviceEnumerator)new MMDeviceEnumerator();
            IMMDeviceCollection col;
            if (en.EnumAudioEndpoints(eCapture, ACTIVO_O_DESACTIVADO, out col) == 0)
            {
                int n; col.GetCount(out n);
                for (int i = 0; i < n; i++)
                {
                    IMMDevice d; col.Item(i, out d);
                    if (d == null) continue;
                    // Se reconoce por el driver, que Windows agrega entre paréntesis aunque el
                    // usuario le cambie el nombre: "CABLE Output (VB-Audio Virtual Cable)" o
                    // "Lepton Supress (VB-Audio Virtual Cable)". (Los A+B/C+D dicen "VB-Audio Cable A"...)
                    string nom = Nombre(d);
                    if (nom.IndexOf("(VB-Audio Virtual Cable)", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        e.Cable = true;
                        if (nom.StartsWith("CABLE Output (", StringComparison.OrdinalIgnoreCase)) e.NombreDeFabrica = true;
                        if (nom.StartsWith(Textos.App + " (", StringComparison.OrdinalIgnoreCase)) e.NombreLepton = true;
                    }
                }
            }
            e.Salida = Predeterminado(en, eRender);
            e.Microfono = Predeterminado(en, eCapture);
            return e;
        }
    }

    // ------------------------------------------------------------------------------------
    // Lectura del zip pegado al final del .exe
    // ------------------------------------------------------------------------------------
    class Tramo : Stream
    {
        readonly Stream b; readonly long ini, largo; long pos;
        public Tramo(Stream b, long ini, long largo) { this.b = b; this.ini = ini; this.largo = largo; }
        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return true; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { return largo; } }
        public override long Position { get { return pos; } set { pos = value; } }
        public override void Flush() { }
        public override int Read(byte[] buf, int off, int n)
        {
            if (pos >= largo) return 0;
            if (n > largo - pos) n = (int)(largo - pos);
            b.Position = ini + pos;
            int r = b.Read(buf, off, n); pos += r; return r;
        }
        public override long Seek(long o, SeekOrigin d)
        {
            pos = (d == SeekOrigin.Begin) ? o : (d == SeekOrigin.Current ? pos + o : largo + o); return pos;
        }
        public override void SetLength(long v) { throw new NotSupportedException(); }
        public override void Write(byte[] a, int b2, int c) { throw new NotSupportedException(); }
    }

    // ------------------------------------------------------------------------------------
    // La instalación
    // ------------------------------------------------------------------------------------
    class Instalacion
    {
        public const string Sha256Cable = "BC44E8974191A5A2427D6C979E2DAB08DBB09925F3F435DFA2F0BA3E45B6EB90";
        public const string FirmanteCable = "CN=BUREL VINCENT Entrepreneur individuel";
        const string Marca = "LEPTONZ1";

        readonly Opciones o; readonly IUi ui; readonly Registro log;
        public volatile bool Cancelado;
        string temporal;
        volatile string inicioAutomatico;    // lo informa instalar.ps1 (null = no se instaló la app)
        volatile string versionAnterior;     // lo informa instalar.ps1 al actualizar (null = no había)

        public Instalacion(Opciones o, IUi ui, Registro log) { this.o = o; this.ui = ui; this.log = log; }

        string Destino
        {
            get
            {
                return o.Destino ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                                 "Programs", "LeptonSupress");
            }
        }

        public int Correr()
        {
            log.Linea("=== Instalador de Lepton Supress " + VersionLepton.Texto + " === exe: " + Application.ExecutablePath);
            temporal = Path.Combine(Path.GetTempPath(), "LS-" + Guid.NewGuid().ToString("N").Substring(0, 8));   // corto: las rutas internas llegan a ~165 caracteres
            try
            {
                if (!Environment.Is64BitOperatingSystem)
                    return Error("Lepton Supress necesita Windows de 64 bits.");

                if (o.SoloCable) return Final(PasoCable(temporal));
                if (o.Actualizar) return Actualizar();

                // 1) Descomprimir
                string raiz = Descomprimir();
                if (raiz == null) return 1;
                string programa = Path.Combine(raiz, "programa");

                // 2) Instalar la app (el instalar.ps1 de siempre)
                int rc = CorrerInstalarPs1(programa, false);
                if (rc == 2)
                {
                    bool m;
                    int r = ui.Elegir(Textos.TituloForzar,
                        "Lepton Supress está abierta y no se pudo cerrar sola.\n\nSi estás en una llamada, tocá " +
                        "\"No, la cierro yo\", terminá la llamada, cerrala (ícono junto al reloj > Salir) y volvé a abrir este instalador.\n\n" +
                        "¿La cierro a la fuerza ahora?", new[] { "Sí, cerrarla", "No, la cierro yo" }, null, false, out m, true);
                    if (r != 0) return Error("No se instaló porque Lepton Supress sigue abierta. Cerrala y volvé a abrir este instalador.");
                    rc = CorrerInstalarPs1(programa, true);
                }
                if (rc != 0) return Error("Falló la copia de Lepton Supress (código " + rc + ").");
                if (Cancelado) return 1;

                // 3) VB-CABLE
                var cable = PasoCable(raiz);

                // 4) Final
                return Final(cable);
            }
            catch (Exception ex)
            {
                log.Linea("ERROR " + ex);
                return Error(ex.Message);
            }
            finally
            {
                ui.Progreso("Borrando archivos temporales...", -1);
                try { if (Directory.Exists(temporal)) Directory.Delete(temporal, true); } catch (Exception ex) { log.Linea("No se pudo borrar " + temporal + ": " + ex.Message); }
                log.Linea("=== fin ===");
            }
        }

        int Error(string texto)
        {
            log.Linea("ERROR: " + texto);
            bool m;
            ui.Elegir(o.Actualizar ? Textos.TituloErrorActualizar : Textos.TituloError, texto + "\n\nSi no sabés cómo seguir, mandale a " + Textos.Soporte +
                      " el archivo:\n" + log.Ruta, new[] { "Cerrar" }, null, false, out m, true);
            return 1;
        }

        string Descomprimir()
        {
            string exe = o.Carga ?? Application.ExecutablePath;
            using (var fs = new FileStream(exe, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            {
                long ini = 0, largo = fs.Length;
                if (o.Carga == null)
                {
                    var cola = new byte[16];
                    fs.Seek(-16, SeekOrigin.End); fs.Read(cola, 0, 16);
                    if (Encoding.ASCII.GetString(cola, 8, 8) != Marca)
                    { Error("Este instalador está incompleto o dañado. Volvé a copiarlo."); return null; }
                    largo = BitConverter.ToInt64(cola, 0);
                    ini = fs.Length - 16 - largo;
                }
                using (var zip = new ZipArchive(new Tramo(fs, ini, largo), ZipArchiveMode.Read))
                {
                    long total = 0, hecho = 0;
                    foreach (var e in zip.Entries) total += e.Length;
                    Directory.CreateDirectory(temporal);
                    string baseTmp = Path.GetFullPath(temporal) + Path.DirectorySeparatorChar;
                    var buf = new byte[1 << 20];
                    int ultimo = -1;
                    foreach (var e in zip.Entries)
                    {
                        if (Cancelado) return null;
                        string dest = Path.GetFullPath(Path.Combine(temporal, e.FullName.Replace('/', '\\')));
                        if (!dest.StartsWith(baseTmp, StringComparison.OrdinalIgnoreCase)) continue;   // ruta rara: se ignora
                        if (e.FullName.EndsWith("/")) { Directory.CreateDirectory(dest); continue; }
                        Directory.CreateDirectory(Path.GetDirectoryName(dest));
                        using (var src = e.Open())
                        using (var dst = File.Create(dest))
                        {
                            int n;
                            while ((n = src.Read(buf, 0, buf.Length)) > 0)
                            {
                                dst.Write(buf, 0, n); hecho += n;
                                int p = (int)(hecho * 100 / Math.Max(1, total));
                                if (p != ultimo) { ultimo = p; ui.Progreso("Preparando los archivos de Lepton Supress...", p); }
                            }
                        }
                    }
                    log.Linea("Descomprimido: " + zip.Entries.Count + " archivos, " + (total / 1048576) + " MB en " + temporal);
                }
            }
            return Path.Combine(temporal, "LeptonSupress");
        }

        // -------------------------------------------------------------------- Modo actualización
        public const string TextoActualizado = "Lepton Supress se actualizó a la versión ";

        int Actualizar()
        {
            log.Linea("MODO ACTUALIZAR. Destino: " + Destino);
            string exe = Path.Combine(Destino, "python", "LeptonSupress.exe");
            // Solo encima de una instalación de Lepton Supress (la marca la deja instalar.ps1).
            if (!File.Exists(Path.Combine(Destino, "LEPTON_SUPRESS.txt")) || !File.Exists(exe))
                return Error("Lepton Supress no está instalada en esta computadora, así que no se puede actualizar.\n\n" +
                             "Para instalarla usá \"Instalar Lepton Supress\".");

            string raiz = Descomprimir();
            if (raiz == null) return 1;
            string programa = Path.Combine(raiz, "programa");
            int rc = CorrerInstalarPs1(programa, false);
            if (rc == 2)
            {
                bool m;
                int r = ui.Elegir(Textos.TituloForzar,
                    "Lepton Supress está abierta y no se pudo cerrar sola.\n\nSi estás en una llamada, tocá " +
                    "\"No, la cierro yo\", terminá la llamada y volvé a tocar \"Actualizar ahora\" en Lepton Supress.\n\n" +
                    "¿La cierro a la fuerza ahora?", new[] { "Sí, cerrarla", "No, la cierro yo" }, null, false, out m, true);
                if (r != 0)
                {
                    log.Linea("No se actualizó: la persona eligió cerrarla ella.");
                    return 1;
                }
                rc = CorrerInstalarPs1(programa, true);
            }
            if (rc != 0)
            {
                // Que la persona no se quede sin la app: se vuelve a abrir la que haya.
                if (File.Exists(exe)) { try { Abrir(exe); } catch (Exception ex) { log.Linea("No se pudo abrir: " + ex.Message); } }
                return Error("No se pudo actualizar Lepton Supress (código " + rc + ").");
            }
            if (o.SimularCanceladoAlActualizar) Cancelado = true;
            if (Cancelado)
            {
                // La persona cerró esta ventana mientras se actualizaba: instalar.ps1 ya había
                // cerrado Lepton Supress, así que se vuelve a abrir la que haya (que nadie se
                // quede sin la app).
                log.Linea("Cancelado después de instalar: se vuelve a abrir la app.");
                if (File.Exists(exe)) { try { Abrir(exe); } catch (Exception ex) { log.Linea("No se pudo abrir: " + ex.Message); } }
                return 1;
            }

            // Se vuelve a abrir y se avisa en corto.
            try { Abrir(exe); } catch (Exception ex) { log.Linea("No se pudo abrir: " + ex.Message); }
            bool marcada;
            ui.Elegir(Textos.TituloActualizado, TextoActualizado + VersionLepton.Texto + ".",
                      new[] { "Cerrar" }, null, false, out marcada, false);
            return 0;
        }

        int CorrerInstalarPs1(string programa, bool forzar)
        {
            ui.Progreso(o.Actualizar ? "Actualizando Lepton Supress (puede tardar un minuto)..."
                                     : "Copiando Lepton Supress a esta computadora (puede tardar un minuto)...", -1);
            var a = new StringBuilder();
            a.Append("-NoProfile -ExecutionPolicy Bypass -File \"" + Path.Combine(programa, "instalacion", "instalar.ps1") + "\" -SinPreguntas");
            if (o.Destino != null) a.Append(" -Destino \"" + o.Destino + "\"");
            if (o.Escritorio != null) a.Append(" -CarpetaEscritorio \"" + o.Escritorio + "\"");
            if (o.Menu != null) a.Append(" -CarpetaMenu \"" + o.Menu + "\"");
            if (forzar) a.Append(" -CerrarSinPreguntar");
            string ps = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "WindowsPowerShell", "v1.0", "powershell.exe");
            var psi = new ProcessStartInfo(ps, a.ToString());
            psi.UseShellExecute = false; psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8; psi.StandardErrorEncoding = Encoding.UTF8;
            log.Linea("instalar.ps1: " + a);
            using (var p = Process.Start(psi))
            {
                p.OutputDataReceived += (s, e) =>
                {
                    if (e.Data == null) return;
                    log.Linea("  ps> " + e.Data);
                    if (e.Data.StartsWith("INICIO_AUTOMATICO=")) inicioAutomatico = e.Data.Substring(18).Trim();
                    if (e.Data.StartsWith("VERSION_ANTERIOR=")) versionAnterior = e.Data.Substring(17).Trim();
                };
                p.ErrorDataReceived += (s, e) => { if (e.Data != null) log.Linea("  ps! " + e.Data); };
                p.BeginOutputReadLine(); p.BeginErrorReadLine();
                p.WaitForExit();
                log.Linea("instalar.ps1 terminó con " + p.ExitCode);
                return p.ExitCode;
            }
        }

        // -------------------------------------------------------------------- VB-CABLE
        public class ResultadoCable
        {
            public bool YaEstaba, Instalado, Falta, CambioPredeterminado;
            public string Motivo = "";
            // Nombre del micrófono virtual: "" (no aplica), "ok" (se renombró ahora), "ya" (ya se llamaba
            // Lepton Supress), "propio" (el usuario le puso otro nombre: no se toca), "despues" (el
            // dispositivo aparece recién al reiniciar: lo hace la app), "manual" (no se pudo: plan B).
            public string Nombre = "";
            public string MotivoNombre = "";
        }

        // Códigos de LeptonSupressAdmin.exe (ver LeptonSupressAdmin.cs).
        const int AdmBien = 0, AdmSinDispositivo = 2, AdmAccesoDenegado = 3, AdmPaqueteAlterado = 5, AdmSetupFallo = 6;
        const int AdmUacCancelado = -1223, AdmNoSeAbrio = -2, AdmNoEsta = -3;

        string RutaAdmin { get { return o.Admin ?? Path.Combine(Destino, "admin", "LeptonSupressAdmin.exe"); } }

        // Abre el ayudante y espera. elevar = con el verbo "runas" (cartel de administrador de Windows).
        // En pruebas (--admin) nunca se eleva: se anota "(elevado)" en el registro.
        int CorrerAdmin(string argumentos, bool elevar)
        {
            string exe = RutaAdmin;
            if (!File.Exists(exe)) { log.Linea("No está el ayudante " + exe); return AdmNoEsta; }
            if (o.Admin != null && o.AdminArgs.Length > 0) argumentos += " " + o.AdminArgs;
            log.Linea("Ayudante" + (elevar ? " (elevado)" : " (sin elevar)") + ": " + exe + " " + argumentos);
            try
            {
                if (elevar && o.SimularUacCancelado) throw new Win32Exception(1223);
                var psi = new ProcessStartInfo(exe, argumentos);
                psi.WorkingDirectory = Path.GetDirectoryName(exe);
                if (elevar && o.Admin == null) { psi.UseShellExecute = true; psi.Verb = "runas"; }
                else { psi.UseShellExecute = false; psi.CreateNoWindow = true; }
                using (var p = Process.Start(psi))
                {
                    p.WaitForExit();
                    log.Linea("El ayudante terminó con código " + p.ExitCode);
                    return p.ExitCode;
                }
            }
            catch (Win32Exception ex)
            {
                log.Linea("No se pudo abrir el ayudante: " + ex.NativeErrorCode + " " + ex.Message);
                return ex.NativeErrorCode == 1223 ? AdmUacCancelado : AdmNoSeAbrio;
            }
        }

        const string ArgRenombrar = "--renombrar-microfono \"" + Textos.App + "\"";

        // VB-CABLE ya instalado con el nombre de fábrica: primero sin cartel; si da "acceso denegado",
        // una vez con permiso de administrador. Nunca pregunta.
        void RenombrarSinInstalar(ResultadoCable res)
        {
            ui.Progreso("Poniéndole el nombre «" + Textos.App + "» al micrófono virtual...", -1);
            int r = CorrerAdmin(ArgRenombrar, false);
            if (r == AdmAccesoDenegado)
            {
                ui.Progreso("Poniéndole el nombre «" + Textos.App + "» al micrófono virtual " +
                            "(Windows te va a pedir permiso de administrador)...", -1);
                r = CorrerAdmin(ArgRenombrar, true);
            }
            AnotarNombre(res, r, false);
        }

        void AnotarNombre(ResultadoCable res, int r, bool recienInstalado)
        {
            if (r == AdmBien)
            {
                EstadoAudio e;
                try { e = Audio.Leer(o); } catch (Exception ex) { log.Linea("No se pudo releer el audio: " + ex.Message); e = new EstadoAudio(); }
                log.Linea("Audio después del nombre: " + e);
                // 0 también es "tenía un nombre propio": se distingue releyendo.
                res.Nombre = (e.Cable && !e.NombreLepton && !e.NombreDeFabrica) ? "propio" : "ok";
                return;
            }
            if (r == AdmSinDispositivo && recienInstalado) { res.Nombre = "despues"; return; }
            res.Nombre = "manual";
            if (r == AdmUacCancelado || r == AdmAccesoDenegado) res.MotivoNombre = "no se dio el permiso de administrador";
            else if (r == AdmSinDispositivo) res.MotivoNombre = "no se encontró el micrófono virtual";
            else if (r == AdmNoEsta || r == AdmNoSeAbrio) res.MotivoNombre = "no se pudo abrir el ayudante de Lepton Supress";
            else res.MotivoNombre = "Windows no dejó cambiarlo (código " + r + ")";
        }

        ResultadoCable PasoCable(string raiz)
        {
            var res = new ResultadoCable();
            ui.Progreso("Revisando el micrófono virtual VB-CABLE...", -1);
            EstadoAudio antes;
            try { antes = Audio.Leer(o); }
            catch (Exception ex) { log.Linea("No se pudo leer el audio de Windows: " + ex.Message); antes = new EstadoAudio(); }
            log.Linea("Audio antes: " + antes);
            if (antes.Cable)
            {
                res.YaEstaba = true; log.Linea("VB-CABLE ya está instalado: se saltea.");
                if (antes.NombreLepton) res.Nombre = "ya";
                else if (antes.NombreDeFabrica) RenombrarSinInstalar(res);
                else { res.Nombre = "propio"; log.Linea("El micrófono virtual tiene un nombre propio: no se toca."); }
                if (res.Nombre == "manual") PantallaNombre(res.MotivoNombre, false);
                return res;
            }

            string paquete = o.PaqueteCable ?? Path.Combine(raiz, "VB-CABLE", "VBCABLE_Driver_Pack46.zip");
            if (!File.Exists(paquete))
            {
                res.Falta = true; res.Motivo = "este instalador no trae VB-CABLE";
                log.Linea("No hay paquete de VB-CABLE en " + paquete); return res;
            }

            // Se verifica el paquete ANTES de ofrecerlo: SHA-256 del zip oficial y firma digital válida de
            // VB-Audio (Vincent Burel) en el setup de 64 bits. (El ayudante lo vuelve a verificar por su
            // cuenta antes de ejecutarlo, porque él corre con administrador.)
            string carpetaCable = Path.Combine(temporal, "VB-CABLE");
            string hash = Sha256(paquete);
            log.Linea("SHA-256 del paquete: " + hash);
            if (!string.Equals(hash, Sha256Cable, StringComparison.OrdinalIgnoreCase))
            { res.Falta = true; res.Motivo = "el paquete de VB-CABLE que trae este instalador no es el esperado; por seguridad no se abrió"; return res; }
            ZipFile_ExtraerTodo(paquete, carpetaCable);
            string setup = Path.Combine(carpetaCable, "VBCABLE_Setup_x64.exe");
            string firma = File.Exists(setup) ? Firma(setup) : "(no está)";
            log.Linea("Firma del setup: " + firma);
            if (!firma.StartsWith("Valid|" + FirmanteCable + ","))
            { res.Falta = true; res.Motivo = "la firma digital del instalador de VB-CABLE no es válida; por seguridad no se abrió"; return res; }

            bool m;
            int r = ui.Elegir(Textos.TituloCable,
                "Para que Meet, Zoom o Teams escuchen tu voz limpia hace falta el micrófono virtual VB-CABLE, " +
                "y en esta computadora no está.\n\n" +
                "Ahora se va a abrir el instalador de VB-CABLE, un producto de VB-Audio.\n" +
                "  • Windows te va a pedir permiso de administrador una sola vez (para instalarlo y ponerle al micrófono el nombre «" + Textos.App + "»).\n" +
                "  • En la ventanita de VB-CABLE tocá \"Install Driver\".\n" +
                "  • Puede parecer colgada unos segundos: esperá el cartel que dice que terminó, y cerrala.\n\n" +
                Textos.Donationware,
                new[] { "Instalar VB-CABLE", "Ahora no" }, null, false, out m, false);
            if (r != 0) { res.Falta = true; res.Motivo = "elegiste no instalarlo ahora"; return res; }

            ui.Progreso("Esperando al instalador de VB-CABLE (tocá \"Install Driver\" y, cuando diga que terminó, cerrá esa ventanita)...", -1);
            // Una sola elevación: el ayudante verifica e instala, y enseguida renombra (con reintentos
            // por si Windows tarda en mostrar el dispositivo).
            int a = CorrerAdmin("--instalar-cable \"" + Path.GetDirectoryName(Path.GetFullPath(paquete)) + "\" " + ArgRenombrar, true);
            if (a == AdmUacCancelado) { res.Falta = true; res.Motivo = "no se dio el permiso de administrador (o se canceló)"; return res; }
            if (a == AdmNoEsta || a == AdmNoSeAbrio) { res.Falta = true; res.Motivo = "no se pudo abrir el ayudante de Lepton Supress"; return res; }
            if (a == AdmPaqueteAlterado) { res.Falta = true; res.Motivo = "el paquete de VB-CABLE no es el esperado; por seguridad no se abrió"; return res; }
            if (a == AdmSetupFallo) { res.Falta = true; res.Motivo = "no se pudo abrir su instalador"; return res; }

            EstadoAudio despues;
            try { despues = Audio.Leer(o); } catch (Exception ex) { log.Linea("No se pudo leer el audio: " + ex.Message); despues = new EstadoAudio(); }
            log.Linea("Audio después: " + despues);
            // Con 0, 2, 3 o 4 el setup ya terminó. Windows a veces muestra el dispositivo recién después
            // de reiniciar: se da por instalado igual y se pide reiniciar.
            res.Instalado = true;
            AnotarNombre(res, a, true);
            res.CambioPredeterminado =
                (despues.Salida != antes.Salida && despues.Salida.IndexOf("CABLE", StringComparison.OrdinalIgnoreCase) >= 0) ||
                (despues.Microfono != antes.Microfono && despues.Microfono.IndexOf("CABLE", StringComparison.OrdinalIgnoreCase) >= 0);
            if (res.CambioPredeterminado)
            {
                while (true)
                {
                    int q = ui.Elegir(Textos.TituloPredeterminados,
                        "¡OJO! Windows cambió tu sonido al cable virtual.\n\n" +
                        "Antes:   parlantes/auriculares: " + Vacio(antes.Salida) + "\n         micrófono: " + Vacio(antes.Microfono) + "\n" +
                        "Ahora:   parlantes/auriculares: " + Vacio(despues.Salida) + "\n         micrófono: " + Vacio(despues.Microfono) + "\n\n" +
                        "Así no vas a escuchar nada. Tocá \"Abrir configuración de sonido\" y volvé a elegir tus auriculares " +
                        "(o parlantes) en \"Salida\" y tu micrófono de siempre en \"Entrada\".",
                        new[] { "Abrir configuración de sonido", "Listo, sigo" }, null, false, out m, true);
                    if (q != 0) break;
                    try { Process.Start("ms-settings:sound"); } catch (Exception ex) { log.Linea("ms-settings: " + ex.Message); }
                }
            }
            if (res.Nombre == "manual") PantallaNombre(res.MotivoNombre, true);
            return res;
        }

        // Plan B: solo si el cambio automático de nombre no se pudo hacer.
        public const string PasosNombre =
            "  1. Tocá \"Abrir configuración de sonido\".\n" +
            "  2. En \"Entrada\", tocá \"CABLE Output (VB-Audio Virtual Cable)\".\n" +
            "  3. Tocá \"Cambiar nombre\", escribí Lepton Supress y tocá \"Cambiar nombre\" otra vez.\n\n" +
            "Va a quedar \"Lepton Supress (VB-Audio Virtual Cable)\". Es opcional: Lepton Supress funciona igual con cualquiera de los dos nombres.";

        void PantallaNombre(string motivo, bool trasReiniciar)
        {
            bool m;
            while (true)
            {
                int q = ui.Elegir(Textos.TituloNombre,
                                  "No se pudo ponerle al micrófono virtual el nombre «" + Textos.App + "» (" + motivo + ").\n\n" +
                                  "Si querés que en Meet, Zoom o Teams aparezca con ese nombre (en vez de \"CABLE Output\"), " +
                                  "hacelo a mano una sola vez" + (trasReiniciar ? ", después de reiniciar la computadora" : "") + ":\n\n" + PasosNombre,
                                  new[] { "Abrir configuración de sonido", "Seguir" }, null, false, out m, false);
                if (q != 0) break;
                try { Process.Start("ms-settings:sound"); } catch (Exception ex) { log.Linea("ms-settings: " + ex.Message); }
            }
        }

        static string Vacio(string s) { return string.IsNullOrEmpty(s) ? "(ninguno)" : s; }

        static string Sha256(string ruta)
        {
            using (var f = File.OpenRead(ruta)) using (var h = SHA256.Create())
                return BitConverter.ToString(h.ComputeHash(f)).Replace("-", "");
        }

        static void ZipFile_ExtraerTodo(string zip, string carpeta)
        {
            Directory.CreateDirectory(carpeta);
            string baseC = Path.GetFullPath(carpeta) + Path.DirectorySeparatorChar;
            using (var z = new ZipArchive(File.OpenRead(zip), ZipArchiveMode.Read))
                foreach (var e in z.Entries)
                {
                    string d = Path.GetFullPath(Path.Combine(carpeta, e.FullName.Replace('/', '\\')));
                    if (!d.StartsWith(baseC, StringComparison.OrdinalIgnoreCase) || e.FullName.EndsWith("/")) continue;
                    Directory.CreateDirectory(Path.GetDirectoryName(d));
                    using (var s = e.Open()) using (var t = File.Create(d)) s.CopyTo(t);
                }
        }

        // Firma Authenticode con la herramienta de Windows (Get-AuthenticodeSignature): "Estado|Sujeto".
        static string Firma(string ruta)
        {
            string ps = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "WindowsPowerShell", "v1.0", "powershell.exe");
            var psi = new ProcessStartInfo(ps, "-NoProfile -Command \"$s=Get-AuthenticodeSignature -LiteralPath $env:LEPTON_FIRMA; " +
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Write-Output ([string]$s.Status + '|' + $s.SignerCertificate.Subject)\"");
            psi.UseShellExecute = false; psi.CreateNoWindow = true; psi.RedirectStandardOutput = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.EnvironmentVariables["LEPTON_FIRMA"] = ruta;
            using (var p = Process.Start(psi)) { string s = p.StandardOutput.ReadToEnd().Trim(); p.WaitForExit(); return s; }
        }

        // -------------------------------------------------------------------- Final
        public const string TextoNombreOk = "El micrófono virtual ahora se llama «" + Textos.App + "».";
        public const string TextoInicioSi = "Lepton Supress se va a abrir sola al prender la computadora. Se puede cambiar en Ajustes.";

        int Final(ResultadoCable c)
        {
            string exe = Path.Combine(Destino, "python", "LeptonSupress.exe");
            var t = new StringBuilder();
            string v = VersionLepton.Texto;
            if (!string.IsNullOrEmpty(versionAnterior) && versionAnterior != v)
                t.Append("Lepton Supress se actualizó de la versión " + versionAnterior + " a la " + v + ".\n");
            else
                t.Append("Lepton Supress quedó instalada (versión " + v + ").\n");
            t.Append("Tiene un acceso directo en el Escritorio y en el menú Inicio.\n");
            if (inicioAutomatico == "activado" || inicioAutomatico == "respetado:si") t.Append(TextoInicioSi + "\n");
            else if (inicioAutomatico == "respetado:no") t.Append("El inicio automático con Windows quedó apagado, como lo tenías. Se puede cambiar en Ajustes.\n");
            else if (inicioAutomatico != null) t.Append("No se pudo activar que Lepton Supress se abra sola al prender la computadora. Se puede activar en Ajustes.\n");
            t.Append("\n");
            if (c.YaEstaba) t.Append("El micrófono virtual VB-CABLE ya estaba instalado.\n");
            if (c.Nombre == "ok") t.Append(TextoNombreOk + "\n");
            if (c.YaEstaba || c.Nombre == "ok") t.Append("\n");
            if (c.Falta)
            {
                t.Append("FALTA EL MICRÓFONO VIRTUAL VB-CABLE (" + c.Motivo + ").\n" +
                         "Sin él, Meet, Zoom o Teams no reciben la voz limpia.\n" +
                         "Para instalarlo hace falta alguien con permisos de administrador: volvé a abrir este instalador " +
                         "(o bajalo de https://vb-audio.com/Cable/ , ver la \"Guía de Lepton Supress\"). " +
                         "Si no sabés quién, preguntale a " + Textos.Soporte + ".\n\n");
            }
            bool m;
            if (c.Instalado)
            {
                t.Append("Se instaló VB-CABLE. REINICIÁ LA COMPUTADORA para terminar (lo pide VB-Audio).");
                if (c.Nombre == "despues")
                    t.Append("\nDespués de reiniciar, Lepton Supress le va a poner al micrófono virtual el nombre «" + Textos.App + "».");
                int r = ui.Elegir(Textos.TituloFinal, t.ToString(), new[] { "Reiniciar ahora", "Más tarde" },
                                  "Abrir Lepton Supress ahora (si elegís \"Más tarde\")", false, out m, true);
                if (r == 0 && !o.Auto)
                {
                    log.Linea("El usuario eligió reiniciar ahora.");
                    var psi = new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "shutdown.exe"),
                                                   "/r /t 15 /c \"Lepton Supress: reinicio para terminar de instalar VB-CABLE\"");
                    psi.UseShellExecute = false; psi.CreateNoWindow = true;
                    Process.Start(psi);
                    return 0;
                }
                if (r == 1 && m) Abrir(exe);
                return 0;
            }
            int q = ui.Elegir(Textos.TituloFinal, t.ToString().TrimEnd(), new[] { Textos.BotonAbrir, "Cerrar" }, null, false, out m, c.Falta);
            if (q == 0) Abrir(exe);
            return 0;
        }

        void Abrir(string exe)
        {
            log.Linea("Abrir: " + exe);
            var psi = new ProcessStartInfo(exe, "-m lepton_supress");
            psi.WorkingDirectory = Destino; psi.UseShellExecute = false;
            Process.Start(psi);
        }
    }

    // ------------------------------------------------------------------------------------
    // Ventana
    // ------------------------------------------------------------------------------------
    class Pantalla : Form, IUi
    {
        readonly Label titulo = new Label(), texto = new Label(), version = new Label();
        readonly ProgressBar barra = new ProgressBar();
        readonly FlowLayoutPanel botones = new FlowLayoutPanel();
        readonly CheckBox casilla = new CheckBox();
        int elegido; readonly ManualResetEvent listo = new ManualResetEvent(false);
        public Instalacion Trabajo;
        bool terminado;

        readonly bool actualizar;

        public Pantalla(Icon icono, bool actualizar)
        {
            this.actualizar = actualizar;
            Text = actualizar ? "Actualizar Lepton Supress" : "Instalar Lepton Supress";
            if (icono != null) Icon = icono;
            Font = new Font("Segoe UI", 10.5f);
            AutoScaleMode = AutoScaleMode.Dpi;
            ClientSize = new Size(640, 420);
            FormBorderStyle = FormBorderStyle.FixedDialog; MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            var cab = new Panel { Dock = DockStyle.Top, Height = 72, BackColor = Color.FromArgb(32, 96, 200) };
            var pic = new PictureBox { Left = 16, Top = 12, Width = 48, Height = 48, SizeMode = PictureBoxSizeMode.StretchImage };
            if (icono != null) pic.Image = new Icon(icono, 48, 48).ToBitmap();
            titulo.SetBounds(76, 12, 540, 36); titulo.ForeColor = Color.White; titulo.Font = new Font("Segoe UI", 15f, FontStyle.Bold);
            titulo.Text = "Lepton Supress";
            // Versión, discreta, debajo del título (el título cambia en cada pantalla; esto no).
            version.SetBounds(78, 48, 540, 18); version.ForeColor = Color.FromArgb(210, 225, 250);
            version.Font = new Font("Segoe UI", 8.5f); version.Text = "Versión " + VersionLepton.Texto;
            cab.Controls.Add(pic); cab.Controls.Add(titulo); cab.Controls.Add(version);
            texto.SetBounds(20, 88, 600, 230); texto.AutoSize = false;
            barra.SetBounds(20, 326, 600, 22);
            casilla.SetBounds(20, 326, 600, 26); casilla.Visible = false;
            botones.SetBounds(20, 362, 600, 44); botones.FlowDirection = FlowDirection.RightToLeft;
            Controls.AddRange(new Control[] { cab, texto, barra, casilla, botones });
            FormClosing += (s, e) =>
            {
                if (terminado) return;
                if (MessageBox.Show(this, this.actualizar ? "¿Cancelar la actualización?" : "¿Cancelar la instalación?", Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes)
                { e.Cancel = true; return; }
                if (Trabajo != null) Trabajo.Cancelado = true;
                elegido = -1; listo.Set();
            };
        }

        void EnUi(Action a) { if (InvokeRequired) Invoke(a); else a(); }

        public void Progreso(string t, int p)
        {
            EnUi(() =>
            {
                texto.Text = t; barra.Visible = true; casilla.Visible = false; botones.Controls.Clear();
                if (p < 0) barra.Style = ProgressBarStyle.Marquee;
                else { barra.Style = ProgressBarStyle.Continuous; barra.Value = Math.Min(100, p); }
            });
        }

        public int Elegir(string tit, string t, string[] bs, string cas, bool casIni, out bool marcada, bool destacado)
        {
            listo.Reset();
            EnUi(() =>
            {
                titulo.Text = tit; texto.Text = t; barra.Visible = false;
                texto.ForeColor = destacado ? Color.FromArgb(150, 30, 30) : SystemColors.ControlText;
                texto.Font = new Font("Segoe UI", destacado ? 11f : 10.5f, destacado ? FontStyle.Bold : FontStyle.Regular);
                casilla.Visible = cas != null; casilla.Text = cas ?? ""; casilla.Checked = casIni;
                botones.Controls.Clear();
                for (int i = 0; i < bs.Length; i++)
                {
                    int k = i;
                    var b = new Button { Text = bs[i], AutoSize = true, Height = 36, Padding = new Padding(8, 0, 8, 0) };
                    b.Click += (s, e) => { elegido = k; listo.Set(); };
                    botones.Controls.Add(b);
                }
                if (bs.Length > 0) ((Button)botones.Controls[0]).Focus();
            });
            listo.WaitOne();
            bool c = false; EnUi(() => { c = casilla.Checked; });
            marcada = c;
            return elegido;
        }

        public void Terminar() { EnUi(() => { terminado = true; Close(); }); }
    }

    static class Programa
    {
        [STAThread]
        static int Main(string[] args)
        {
            var o = Opciones.Leer(args);
            var log = new Registro(o.Log ?? Path.Combine(Path.GetTempPath(), "LeptonSupress-instalacion.log"));
            if (Array.IndexOf(args, "--leer-audio") >= 0)       // solo lee (diagnóstico/pruebas)
            {
                try { log.Linea("AUDIO " + Audio.Leer(o)); return 0; }
                catch (Exception ex) { log.Linea("AUDIO ERROR " + ex); return 1; }
            }
            if (o.Auto)
            {
                var ins = new Instalacion(o, new UiAuto(o, log), log);
                return ins.Correr();
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Icon icono = null;
            try { icono = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
            var pant = new Pantalla(icono, o.Actualizar);
            var trabajo = new Instalacion(o, pant, log);
            pant.Trabajo = trabajo;
            int codigo = 0;
            pant.Shown += (s, e) =>
            {
                var h = new Thread(() => { codigo = trabajo.Correr(); pant.Terminar(); });
                h.IsBackground = true; h.SetApartmentState(ApartmentState.STA); h.Start();
            };
            Application.Run(pant);
            return codigo;
        }
    }
}
