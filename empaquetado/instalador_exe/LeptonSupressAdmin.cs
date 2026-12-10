// Ayudante de Lepton Supress para el micrófono virtual: LeptonSupressAdmin.exe
// Se compila con el csc.exe de .NET Framework 4 que trae Windows (ver armar.py). C# 5.
// Queda instalado en <instalación>\admin\LeptonSupressAdmin.exe.
//
// Manifest "asInvoker": NO pide administrador por sí mismo. Quien lo llama decide:
//   - para renombrar, primero lo abre normal; solo si devuelve 3 (acceso denegado) lo vuelve a
//     abrir con el verbo "runas" (cartel de administrador de Windows);
//   - para --instalar-cable lo abre siempre con "runas" (el driver necesita administrador) y, ya
//     con permiso, en la misma ejecución renombra (un solo cartel).
//
// Comandos (se pueden combinar; se hacen SIEMPRE en este orden):
//   --instalar-cable "<carpeta>"          verifica el paquete oficial de VB-CABLE de esa carpeta
//                                         (VBCABLE_Driver_Pack46.zip, SHA-256 fijo) y el setup que trae
//                                         adentro (SHA-256 fijo), y abre ESE setup a la vista; espera a
//                                         que se cierre. No ejecuta ningún otro programa. Requiere
//                                         administrador (si no lo tiene devuelve 3 sin hacer nada).
//   --renombrar-microfono "<nombre>"      le pone ese nombre al micrófono del cable (endpoint de
//                                         CAPTURA "... (VB-Audio Virtual Cable)"), SOLO si hoy tiene el
//                                         nombre de fábrica exacto "CABLE Output". Si ya se llama así o
//                                         el usuario le puso otro nombre propio, no lo toca (código 0).
//                                         Antes de escribir guarda el nombre original en
//                                         <instalación>\nombre_original_microfono.txt.
//   --restaurar-nombre                    vuelve al nombre guardado (o "CABLE Output" si no hay), solo si
//                                         hoy se llama "Lepton Supress".
//   --leer                                solo lee y anota los micrófonos del cable (diagnóstico).
//
// Cómo se cambia el nombre (API documentada de Core Audio, lo mismo que el panel de Sonido):
//   IMMDeviceEnumerator::EnumAudioEndpoints(eCapture) -> IMMDevice::OpenPropertyStore(STGM_READWRITE)
//   -> IPropertyStore::SetValue(PKEY_Device_DeviceDesc) -> IPropertyStore::Commit.
//   Windows arma el nombre visible (PKEY_Device_FriendlyName) como
//   "<PKEY_Device_DeviceDesc> (<PKEY_DeviceInterface_FriendlyName>)":
//   "CABLE Output (VB-Audio Virtual Cable)" -> "Lepton Supress (VB-Audio Virtual Cable)".
//   Microsoft documenta que sin administrador el almacén es de solo lectura; en la práctica (Windows 11
//   build 26200) la escritura funcionó sin administrador. Por eso se intenta primero sin cartel.
//   Los lados de reproducción ("CABLE Input") no se tocan.
//
// CÓDIGOS DE SALIDA (los usan el instalador, el desinstalador y la app):
//   0 = bien: renombrado/restaurado, o ya tenía ese nombre, o tiene un nombre propio del usuario
//       (no se toca), o el setup de VB-CABLE terminó
//   1 = uso incorrecto (parámetros inválidos)
//   2 = no se encontró el micrófono del cable (puede aparecer recién después de reiniciar)
//   3 = acceso denegado / falta administrador  -> SOLO este código justifica reintentar con "runas"
//   4 = otra falla de escritura (Windows no lo guardó o no lo muestra)
//   5 = paquete de VB-CABLE alterado o incompleto: no se ejecutó nada
//   6 = no se pudo abrir el setup de VB-CABLE
//   7 = error inesperado (ver el registro)
//   8 = (solo ejecutable de PRUEBA) se negó a correr con administrador
//
// Registro: <instalación>\registro_admin.txt (se agrega al final).
//
// Compilado con /define:PRUEBAS sale un ejecutable de PRUEBA (nunca se distribuye): admite una capa
// de audio simulada y un setup falso, se niega a correr elevado y NUNCA escribe en un dispositivo real.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;

namespace LeptonSupressAdmin
{
    static class Codigo
    {
        public const int Bien = 0, Uso = 1, SinDispositivo = 2, AccesoDenegado = 3, FalloEscritura = 4,
                         PaqueteAlterado = 5, SetupFallo = 6, Inesperado = 7, PruebaElevada = 8;
    }

    class Registro
    {
        readonly string ruta;
        public Registro(string ruta) { this.ruta = ruta; }
        public void Linea(string s)
        {
            try { File.AppendAllText(ruta, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + s + Environment.NewLine, Encoding.UTF8); }
            catch { }
        }
    }

    // ------------------------------------------------------------------------------------
    // Micrófonos del cable
    // ------------------------------------------------------------------------------------
    class Microfono
    {
        public string Id = "", Nombre = "", Descripcion = "";
        public object Nativo;      // IMMDevice (Core Audio) o null (simulado)
        public override string ToString() { return "'" + Nombre + "' (descripción '" + Descripcion + "', id " + Id + ")"; }
    }

    interface IDispositivos
    {
        List<Microfono> Buscar();                                    // micrófonos "... (VB-Audio Virtual Cable)"
        // Devuelve Codigo.Bien, Codigo.AccesoDenegado o Codigo.FalloEscritura.
        int Escribir(Microfono m, string descripcion, out string error);
    }

    class CoreAudio : IDispositivos
    {
        [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumerator { }

        [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IMMDeviceEnumerator
        {
            [PreserveSig] int EnumAudioEndpoints(int dataFlow, int stateMask, out IMMDeviceCollection devices);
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
            [PreserveSig] int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
        }

        // Orden de la vtable según propsys.h: GetCount, GetAt, GetValue, SetValue, Commit.
        [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IPropertyStore
        {
            [PreserveSig] int GetCount(out int c);
            [PreserveSig] int GetAt(int i, out PropKey k);
            [PreserveSig] int GetValue(ref PropKey k, out PropVariant v);
            [PreserveSig] int SetValue(ref PropKey k, ref PropVariant v);
            [PreserveSig] int Commit();
        }

        [StructLayout(LayoutKind.Sequential)] struct PropKey { public Guid fmtid; public int pid; }
        [StructLayout(LayoutKind.Explicit)] struct PropVariant
        {
            [FieldOffset(0)] public ushort vt;
            [FieldOffset(8)] public IntPtr p;
            [FieldOffset(16)] public IntPtr p2;
        }
        [DllImport("ole32.dll")] static extern int PropVariantClear(ref PropVariant v);

        const int eCapture = 1;
        const int STGM_READ = 0, STGM_READWRITE = 2;
        const ushort VT_LPWSTR = 31;
        const int E_ACCESSDENIED = unchecked((int)0x80070005), STG_E_ACCESSDENIED = unchecked((int)0x80030005);
        // DEVICE_STATE_ACTIVE | DEVICE_STATE_DISABLED | DEVICE_STATE_UNPLUGGED (no los "no presentes")
        const int ESTADOS = 0x1 | 0x2 | 0x8;
        static readonly Guid FmtDevice = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0");
        static PropKey DeviceDesc { get { return new PropKey { fmtid = FmtDevice, pid = 2 }; } }     // PKEY_Device_DeviceDesc
        static PropKey FriendlyName { get { return new PropKey { fmtid = FmtDevice, pid = 14 }; } }  // PKEY_Device_FriendlyName

        public const string MarcaCable = "(VB-Audio Virtual Cable)";

        static string Texto(IPropertyStore ps, PropKey k)
        {
            PropVariant v;
            if (ps.GetValue(ref k, out v) != 0) return "";
            string s = (v.vt == VT_LPWSTR) ? Marshal.PtrToStringUni(v.p) : "";
            PropVariantClear(ref v);
            return s ?? "";
        }

        public List<Microfono> Buscar()
        {
            var lista = new List<Microfono>();
            var en = (IMMDeviceEnumerator)new MMDeviceEnumerator();
            IMMDeviceCollection col;
            int hr = en.EnumAudioEndpoints(eCapture, ESTADOS, out col);
            if (hr != 0) throw new COMException("EnumAudioEndpoints", hr);
            int n; col.GetCount(out n);
            for (int i = 0; i < n; i++)
            {
                IMMDevice d;
                if (col.Item(i, out d) != 0 || d == null) continue;
                IPropertyStore ps;
                if (d.OpenPropertyStore(STGM_READ, out ps) != 0 || ps == null) continue;
                string nombre = Texto(ps, FriendlyName), desc = Texto(ps, DeviceDesc);
                Marshal.ReleaseComObject(ps);
                // Solo el VB-CABLE común: "X (VB-Audio Virtual Cable)". Los A+B / C+D se llaman distinto.
                if (nombre.IndexOf(MarcaCable, StringComparison.OrdinalIgnoreCase) < 0) continue;
                string id; d.GetId(out id);
                lista.Add(new Microfono { Id = id ?? "", Nombre = nombre, Descripcion = desc, Nativo = d });
            }
            return lista;
        }

        static int Clasificar(int hr) { return (hr == E_ACCESSDENIED || hr == STG_E_ACCESSDENIED) ? Codigo.AccesoDenegado : Codigo.FalloEscritura; }

        public int Escribir(Microfono m, string descripcion, out string error)
        {
#if PRUEBAS
            // El ejecutable de prueba NUNCA escribe en un dispositivo real (en Windows 11 la escritura
            // funcionó incluso sin administrador). La lógica se prueba con la capa simulada.
            error = "el ejecutable de prueba no escribe en dispositivos reales";
            return Codigo.FalloEscritura;
#else
            error = "";
            var d = (IMMDevice)m.Nativo;
            IPropertyStore ps;
            int hr = d.OpenPropertyStore(STGM_READWRITE, out ps);
            if (hr != 0 || ps == null)
            {
                error = "OpenPropertyStore(STGM_READWRITE) devolvió 0x" + hr.ToString("X8");
                return Clasificar(hr);
            }
            var v = new PropVariant { vt = VT_LPWSTR, p = Marshal.StringToCoTaskMemUni(descripcion) };
            try
            {
                var k = DeviceDesc;
                hr = ps.SetValue(ref k, ref v);
                if (hr != 0) { error = "SetValue devolvió 0x" + hr.ToString("X8"); return Clasificar(hr); }
                hr = ps.Commit();
                if (hr != 0) { error = "Commit devolvió 0x" + hr.ToString("X8"); return Clasificar(hr); }
                return Codigo.Bien;
            }
            finally
            {
                PropVariantClear(ref v);          // libera el texto (CoTaskMemFree)
                Marshal.ReleaseComObject(ps);
            }
#endif
        }
    }

#if PRUEBAS
    // Capa simulada (solo en el ejecutable de prueba): un archivo clave=valor.
    //   existe=si|no        aparece_en=<n>   (aparece recién en la búsqueda número n)
    //   descripcion=CABLE Output
    //   escritura=ok|denegada|falla           denegar=<n> (las primeras n escrituras dan acceso denegado)
    //   escrituras=<n>                        (cuántas escrituras se hicieron; lo actualiza la capa)
    class Simulado : IDispositivos
    {
        readonly string archivo; int busquedas;
        public Simulado(string archivo) { this.archivo = archivo; }
        Dictionary<string, string> Leer()
        {
            var d = new Dictionary<string, string>();
            foreach (var l in File.ReadAllLines(archivo, Encoding.UTF8))
            {
                int i = l.IndexOf('='); if (i > 0) d[l.Substring(0, i).Trim()] = l.Substring(i + 1).Trim();
            }
            return d;
        }
        void Guardar(Dictionary<string, string> d)
        {
            var sb = new StringBuilder();
            foreach (var kv in d) sb.Append(kv.Key + "=" + kv.Value + "\n");
            File.WriteAllText(archivo, sb.ToString(), new UTF8Encoding(false));
        }
        static string Val(Dictionary<string, string> d, string k, string pd) { string v; return d.TryGetValue(k, out v) ? v : pd; }
        static int Num(Dictionary<string, string> d, string k) { int n; int.TryParse(Val(d, k, "0"), out n); return n; }
        public List<Microfono> Buscar()
        {
            busquedas++;
            var d = Leer(); var l = new List<Microfono>();
            int desde = Math.Max(1, Num(d, "aparece_en"));
            if (Val(d, "existe", "si") == "si" && busquedas >= desde)
            {
                string desc = Val(d, "descripcion", "CABLE Output");
                l.Add(new Microfono { Id = "{simulado}", Descripcion = desc, Nombre = desc + " " + CoreAudio.MarcaCable });
            }
            return l;
        }
        public int Escribir(Microfono m, string descripcion, out string error)
        {
            error = "";
            var d = Leer();
            int denegar = Num(d, "denegar");
            if (denegar > 0) { d["denegar"] = (denegar - 1).ToString(); Guardar(d); error = "acceso denegado (simulado)"; return Codigo.AccesoDenegado; }
            string modo = Val(d, "escritura", "ok");
            if (modo == "denegada") { error = "acceso denegado (simulado)"; return Codigo.AccesoDenegado; }
            if (modo != "ok") { error = "escritura simulada rechazada"; return Codigo.FalloEscritura; }
            d["descripcion"] = descripcion;
            d["escrituras"] = (Num(d, "escrituras") + 1).ToString();
            Guardar(d);
            return Codigo.Bien;
        }
    }
#endif

    // ------------------------------------------------------------------------------------
    // Programa
    // ------------------------------------------------------------------------------------
    class Ayudante
    {
        public const string PaqueteCable = "VBCABLE_Driver_Pack46.zip";
        public const string Sha256Paquete = "BC44E8974191A5A2427D6C979E2DAB08DBB09925F3F435DFA2F0BA3E45B6EB90";
        public const string SetupCable = "VBCABLE_Setup_x64.exe";
        public const string Sha256Setup = "734C35DFA6D98F48782A451633CEB471166EC70D60482FD89A1123D0EE3C4F41";
        public const string NombreDeFabrica = "CABLE Output";
        public const string NombreApp = "Lepton Supress";
        public const string ArchivoOriginal = "nombre_original_microfono.txt";
        public const int SegundosEsperaTrasSetup = 30;

        readonly Registro log; readonly IDispositivos disp; readonly string instalacion;
        public string CarpetaTemporal;      // dónde se descomprime VB-CABLE
        public string SetupFalso, SetupFalsoArgs = "";

        public Ayudante(Registro log, IDispositivos disp, string instalacion)
        { this.log = log; this.disp = disp; this.instalacion = instalacion; }

        string RutaOriginal { get { return Path.Combine(instalacion, ArchivoOriginal); } }

        static string Sha256(byte[] datos)
        {
            using (var h = SHA256.Create()) return BitConverter.ToString(h.ComputeHash(datos)).Replace("-", "");
        }
        static string Sha256(Stream s)
        {
            using (var h = SHA256.Create()) return BitConverter.ToString(h.ComputeHash(s)).Replace("-", "");
        }

        // ---------------------------------------------------------------- VB-CABLE
        public int InstalarCable(string carpeta)
        {
            string zip = Path.Combine(carpeta ?? "", PaqueteCable);
            log.Linea("Instalar VB-CABLE desde " + zip);
            if (!File.Exists(zip)) { log.Linea("No está el paquete: no se ejecuta nada."); return Codigo.PaqueteAlterado; }
            // Se lee UNA vez a memoria: lo que se verifica es exactamente lo que se descomprime.
            byte[] datos = File.ReadAllBytes(zip);
            string h = Sha256(datos);
            log.Linea("SHA-256 del paquete: " + h);
            if (!string.Equals(h, Sha256Paquete, StringComparison.OrdinalIgnoreCase))
            { log.Linea("PAQUETE ALTERADO (se esperaba " + Sha256Paquete + "): no se ejecuta nada."); return Codigo.PaqueteAlterado; }

            string dir = Path.Combine(CarpetaTemporal, "LeptonSupress-VBCABLE-" + Guid.NewGuid().ToString("N").Substring(0, 8));
            FileStream retenido = null;
            try
            {
                CrearCarpetaProtegida(dir);
                string baseDir = Path.GetFullPath(dir) + Path.DirectorySeparatorChar;
                using (var z = new ZipArchive(new MemoryStream(datos), ZipArchiveMode.Read))
                    foreach (var e in z.Entries)
                    {
                        string d = Path.GetFullPath(Path.Combine(dir, e.FullName.Replace('/', '\\')));
                        if (!d.StartsWith(baseDir, StringComparison.OrdinalIgnoreCase) || e.FullName.EndsWith("/")) continue;
                        Directory.CreateDirectory(Path.GetDirectoryName(d));
                        using (var s = e.Open()) using (var t = File.Create(d)) s.CopyTo(t);
                    }
                string setup = Path.Combine(dir, SetupCable);
                if (!File.Exists(setup)) { log.Linea("El paquete no trae " + SetupCable + "."); return Codigo.PaqueteAlterado; }
                // Se deja abierto (lectura compartida) para que nadie lo cambie entre la verificación y la ejecución.
                retenido = new FileStream(setup, FileMode.Open, FileAccess.Read, FileShare.Read);
                string hs = Sha256(retenido);
                log.Linea("SHA-256 del setup: " + hs);
                if (!string.Equals(hs, Sha256Setup, StringComparison.OrdinalIgnoreCase))
                { log.Linea("SETUP ALTERADO (se esperaba " + Sha256Setup + "): no se ejecuta."); return Codigo.PaqueteAlterado; }

                ProcessStartInfo psi;
#if PRUEBAS
                if (SetupFalso == null) { log.Linea("PRUEBA: sin --setup-falso el ejecutable de prueba no corre ningún setup."); return Codigo.Uso; }
                log.Linea("PRUEBA: paquete y setup verificados; en vez del setup real se corre el falso: " + SetupFalso);
                psi = new ProcessStartInfo(SetupFalso, SetupFalsoArgs);
                psi.UseShellExecute = false; psi.CreateNoWindow = true;
#else
                psi = new ProcessStartInfo(setup);
                psi.UseShellExecute = true;           // a la vista; ya corre con administrador
#endif
                psi.WorkingDirectory = dir;
                log.Linea("Se abre el setup oficial de VB-CABLE y se espera a que se cierre.");
                try
                {
                    using (var p = Process.Start(psi))
                    {
                        p.WaitForExit();
                        log.Linea("El setup de VB-CABLE terminó con código " + p.ExitCode + ".");
                    }
                }
                catch (Exception ex)
                {
                    log.Linea("No se pudo abrir el setup: " + ex.Message);
                    return Codigo.SetupFallo;
                }
                return Codigo.Bien;
            }
            catch (UnauthorizedAccessException ex)
            {
                log.Linea("Sin permiso para preparar el setup: " + ex.Message);
                return Codigo.AccesoDenegado;
            }
            finally
            {
                if (retenido != null) retenido.Dispose();
                try { if (Directory.Exists(dir)) Directory.Delete(dir, true); }
                catch (Exception ex) { log.Linea("No se pudo borrar " + dir + ": " + ex.Message); }
            }
        }

        // Carpeta a la que solo pueden escribir SYSTEM y Administradores (no el usuario común).
        static void CrearCarpetaProtegida(string dir)
        {
            var seg = new DirectorySecurity();
            seg.SetAccessRuleProtection(true, false);
            var herencia = InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit;
            seg.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null),
                FileSystemRights.FullControl, herencia, PropagationFlags.None, AccessControlType.Allow));
            seg.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null),
                FileSystemRights.FullControl, herencia, PropagationFlags.None, AccessControlType.Allow));
#if PRUEBAS
            // El ejecutable de prueba corre sin administrador: necesita poder borrar su carpeta.
            seg.AddAccessRule(new FileSystemAccessRule(WindowsIdentity.GetCurrent().User,
                FileSystemRights.FullControl, herencia, PropagationFlags.None, AccessControlType.Allow));
#endif
            Directory.CreateDirectory(dir, seg);
        }

        // ---------------------------------------------------------------- Nombre
        List<Microfono> BuscarConEspera(int segundos)
        {
            var limite = DateTime.UtcNow.AddSeconds(segundos);
            while (true)
            {
                List<Microfono> l;
                try { l = disp.Buscar(); }
                catch (Exception ex) { log.Linea("No se pudo leer el audio de Windows: " + ex.Message); l = new List<Microfono>(); }
                if (l.Count > 0 || DateTime.UtcNow >= limite) return l;
                Thread.Sleep(1000);
            }
        }

        // Cambia "desde" -> "hacia". Si hoy se llama "hacia": nada. Si tiene otro nombre: nada (nombre propio).
        int Cambiar(string desde, string hacia, int segundosEspera, bool guardarOriginal)
        {
            var lista = BuscarConEspera(segundosEspera);
            if (lista.Count == 0) { log.Linea("No se encontró el micrófono de VB-CABLE."); return Codigo.SinDispositivo; }
            bool escribio = false;
            foreach (var m in lista)
            {
                log.Linea("Encontrado: " + m);
                if (m.Descripcion == hacia) { log.Linea("Ya se llama '" + hacia + "': no se cambia nada."); continue; }
                if (m.Descripcion != desde)
                {
                    log.Linea("Ya tiene nombre propio ('" + m.Descripcion + "', no es '" + desde + "'): no se toca.");
                    continue;
                }
                if (guardarOriginal)
                {
                    // El original siempre es el de fábrica (solo se renombra desde ahí). Si no se puede
                    // guardar, se sigue igual: --restaurar-nombre vuelve al de fábrica.
                    try
                    {
                        File.WriteAllText(RutaOriginal, m.Descripcion + Environment.NewLine, new UTF8Encoding(false));
                        log.Linea("Nombre original guardado en " + RutaOriginal + ": '" + m.Descripcion + "'.");
                    }
                    catch (Exception ex) { log.Linea("Aviso: no se pudo guardar el nombre original: " + ex.Message); }
                }
                string error;
                int r = disp.Escribir(m, hacia, out error);
                if (r != Codigo.Bien)
                {
                    log.Linea((r == Codigo.AccesoDenegado ? "ACCESO DENEGADO: " : "FALLÓ la escritura: ") + error);
                    return r;
                }
                escribio = true;
                log.Linea("Escrito PKEY_Device_DeviceDesc = '" + hacia + "' y confirmado (Commit).");
            }
            return escribio ? Verificar(hacia) : Codigo.Bien;
        }

        int Verificar(string esperado)
        {
            List<Microfono> l;
            try { l = disp.Buscar(); }
            catch (Exception ex) { log.Linea("No se pudo releer: " + ex.Message); return Codigo.FalloEscritura; }
            bool ok = false;
            foreach (var m in l)
            {
                log.Linea("Ahora: " + m);
                if (m.Descripcion == esperado && m.Nombre.StartsWith(esperado + " (", StringComparison.Ordinal)) ok = true;
            }
            log.Linea(ok ? "Verificado: el nombre visible es '" + esperado + " " + CoreAudio.MarcaCable + "'."
                         : "Windows no muestra el nombre nuevo.");
            return ok ? Codigo.Bien : Codigo.FalloEscritura;
        }

        public int Renombrar(string nuevo, int segundosEspera)
        {
            log.Linea("Renombrar el micrófono del cable de '" + NombreDeFabrica + "' a '" + nuevo +
                      "' (espera hasta " + segundosEspera + " s a que aparezca).");
            return Cambiar(NombreDeFabrica, nuevo, segundosEspera, true);
        }

        public int Restaurar()
        {
            string original = NombreDeFabrica;
            if (File.Exists(RutaOriginal))
            {
                string s = File.ReadAllText(RutaOriginal, Encoding.UTF8).Trim();
                if (NombreValido(s)) original = s;
                else log.Linea("El nombre guardado no es válido; se usa el de fábrica.");
            }
            else log.Linea("No hay nombre original guardado: se usa el de fábrica.");
            log.Linea("Restaurar el nombre del micrófono del cable de '" + NombreApp + "' a '" + original + "'.");
            int r = Cambiar(NombreApp, original, 3, false);
            if (r == Codigo.Bien)
            {
                try { if (File.Exists(RutaOriginal)) File.Delete(RutaOriginal); } catch (Exception ex) { log.Linea("No se pudo borrar " + RutaOriginal + ": " + ex.Message); }
            }
            return r;
        }

        public void Leer()
        {
            try { foreach (var m in disp.Buscar()) log.Linea("LEER: " + m); }
            catch (Exception ex) { log.Linea("LEER: error " + ex.Message); }
        }

        public static bool NombreValido(string s)
        {
            if (string.IsNullOrEmpty(s) || s.Trim() != s || s.Length > 60) return false;
            foreach (char c in s) if (char.IsControl(c)) return false;
            return true;
        }
    }

    static class Programa
    {
        static bool EsAdministrador()
        {
            using (var id = WindowsIdentity.GetCurrent())
                return new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator);
        }

        [STAThread]
        static int Main(string[] args)
        {
            // <instalación> = la carpeta de arriba de admin\ (donde está este .exe).
            string exe = System.Reflection.Assembly.GetExecutingAssembly().Location;
            string instalacion = Path.GetDirectoryName(Path.GetDirectoryName(exe));
            string cable = null, nombre = null; bool restaurar = false, leer = false, instalarCable = false, renombrar = false;
            string setupFalso = null, setupFalsoArgs = "", temporal = null;
#if PRUEBAS
            string simular = null;
#endif
            int espera = Ayudante.SegundosEsperaTrasSetup;
            bool malos = false;
            for (int i = 0; i < args.Length; i++)
            {
                string k = args[i].ToLowerInvariant();
                bool hay = i + 1 < args.Length;
                if (k == "--instalar-cable" && hay) { instalarCable = true; cable = args[++i]; }
                else if (k == "--renombrar-microfono" && hay) { renombrar = true; nombre = args[++i]; }
                else if (k == "--restaurar-nombre") restaurar = true;
                else if (k == "--leer") leer = true;
#if PRUEBAS
                else if (k == "--instalacion" && hay) instalacion = args[++i];
                else if (k == "--simular-dispositivos" && hay) simular = args[++i];
                else if (k == "--setup-falso" && hay) setupFalso = args[++i];
                else if (k == "--setup-falso-args" && hay) setupFalsoArgs = args[++i];
                else if (k == "--temporal" && hay) temporal = args[++i];
                else if (k == "--espera" && hay) int.TryParse(args[++i], out espera);
#endif
                else malos = true;
            }
            bool admin = EsAdministrador();
            var log = new Registro(Path.Combine(instalacion, "registro_admin.txt"));
            log.Linea("=== LeptonSupressAdmin " + string.Join(" ", args) + " (administrador: " + (admin ? "sí" : "no") + ")");
#if PRUEBAS
            if (admin) { log.Linea("El ejecutable de PRUEBA no corre con administrador."); return Codigo.PruebaElevada; }
#endif
            if (malos || !(instalarCable || renombrar || restaurar || leer) || (renombrar && !Ayudante.NombreValido(nombre)))
            {
                log.Linea("Uso incorrecto (parámetros inválidos).");
                return Codigo.Uso;
            }
            try
            {
                IDispositivos disp = new CoreAudio();
#if PRUEBAS
                if (simular != null) disp = new Simulado(simular);
#else
                if (instalarCable && !admin)
                {
                    log.Linea("Instalar VB-CABLE necesita administrador: no se hizo nada.");
                    return Codigo.AccesoDenegado;
                }
#endif
                var a = new Ayudante(log, disp, instalacion);
                a.CarpetaTemporal = temporal ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "Temp");
                a.SetupFalso = setupFalso; a.SetupFalsoArgs = setupFalsoArgs;
                int r = Codigo.Bien;
                if (leer) a.Leer();
                if (instalarCable)
                {
                    r = a.InstalarCable(cable);
                    if (r != Codigo.Bien) { log.Linea("=== fin, código " + r); return r; }
                }
                if (renombrar)
                {
                    // Recién instalado, Windows puede tardar unos segundos en mostrar el dispositivo.
                    r = a.Renombrar(nombre, instalarCable ? espera : 3);
                    if (r != Codigo.Bien) { log.Linea("=== fin, código " + r); return r; }
                }
                if (restaurar) r = a.Restaurar();
                log.Linea("=== fin, código " + r);
                return r;
            }
            catch (Exception ex)
            {
                log.Linea("ERROR " + ex);
                return Codigo.Inesperado;
            }
        }
    }
}
