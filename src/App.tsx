import { useMemo, useState } from 'react';
import {
  Check,
  Copy,
  Database,
  Download,
  FileCode2,
  RotateCcw,
  Search,
  Terminal,
} from 'lucide-react';
import {
  buildConfiguredScript,
  DEFAULT_CONFIG,
  normalizarNombreEmpresa,
  probarExtraccionContacto,
  type ScraperConfig,
} from './utils/scriptCustomizer';

type ActiveTab = 'codigo' | 'instalacion' | 'esquema';

interface SectionJump {
  label: string;
  marker: string;
}

const CODE_SECTIONS: SectionJump[] = [
  { label: 'Configuración', marker: '# CONFIGURACIÓN GLOBAL Y CONSTANTES' },
  { label: 'Normalización y Regex', marker: '# FUNCIONES UTILITARIAS DE LIMPIEZA' },
  { label: 'Base de Datos SQLite', marker: '# CAPA DE PERSISTENCIA SQLITE' },
  { label: 'Enriquecimiento Requests', marker: '# MÓDULO DE ENRIQUECIMIENTO SECUNDARIO' },
  { label: 'Scraper ACOPROVI', marker: '# SCRAPER 1: ACOPROVI' },
  { label: 'Scraper Pro Consumidor', marker: '# SCRAPER 2: PRO CONSUMIDOR' },
  { label: 'Orquestación', marker: '# ORQUESTACIÓN PRINCIPAL' },
];

const SQLITE_COLUMNS = [
  { name: 'id', type: 'INTEGER PRIMARY KEY', detail: 'Autoincremental interno' },
  { name: 'nombre_normalizado', type: 'TEXT UNIQUE', detail: 'Clave de deduplicación en mayúsculas sin S.R.L./S.A.' },
  { name: 'nombre_comercial', type: 'TEXT NOT NULL', detail: 'Nombre comercial detectado en directorio' },
  { name: 'razon_social', type: 'TEXT NOT NULL', detail: 'Denominación legal o "No disponible"' },
  { name: 'telefono', type: 'TEXT NOT NULL', detail: 'Formato 809/829/849-XXX-XXXX o "No disponible"' },
  { name: 'email', type: 'TEXT NOT NULL', detail: 'Correo de directorio o página de Contacto' },
  { name: 'direccion', type: 'TEXT NOT NULL', detail: 'Dirección física en RD o "No disponible"' },
  { name: 'sitio_web', type: 'TEXT NOT NULL', detail: 'URL corporativa externa validada' },
  { name: 'categoria', type: 'TEXT NOT NULL', detail: 'Categoría de socio o registro inmobiliario' },
  { name: 'fuente', type: 'TEXT NOT NULL', detail: 'ACOPROVI, PRO_CONSUMIDOR o combinación' },
  { name: 'url_ficha', type: 'TEXT NOT NULL', detail: 'Enlace interno usado para enriquecimiento' },
];

const INSTALL_STEPS = [
  {
    step: '01. Crear y activar entorno virtual (opcional)',
    note: 'Aísla las dependencias del proyecto en tu máquina local.',
    command: 'python -m venv venv && source venv/bin/activate',
  },
  {
    step: '02. Instalar librerías de Python requeridas',
    note: 'Instala Playwright, BeautifulSoup4, Pandas, OpenPyXL y Requests.',
    command: 'pip install playwright beautifulsoup4 pandas openpyxl requests',
  },
  {
    step: '03. Descargar el navegador Chromium para Playwright',
    note: 'Necesario para renderizar contenido dinámico en modo headless.',
    command: 'playwright install chromium',
  },
  {
    step: '04. Ejecutar el extractor de directorios',
    note: 'Genera la base SQLite y exporta los archivos Excel y CSV al finalizar.',
    command: 'python scraper_directorios_rd.py',
  },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>('codigo');
  const [config, setConfig] = useState<ScraperConfig>(DEFAULT_CONFIG);
  const [searchQuery, setSearchQuery] = useState('');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [selectedLine, setSelectedLine] = useState<number | null>(null);

  // Probador en vivo de normalización y regex
  const [testCompanyName, setTestCompanyName] = useState('Constructora Bisonó, S.R.L.');
  const [testContactText, setTestContactText] = useState(
    'Contáctenos al 809 555 1234 o (829)-444-9876 · ventas@constructorabisono.com.do'
  );

  const generatedScript = useMemo(() => buildConfiguredScript(config), [config]);
  const scriptLines = useMemo(() => generatedScript.split('\n'), [generatedScript]);

  const filteredLineIndices = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return null;
    const matches: number[] = [];
    scriptLines.forEach((line, idx) => {
      if (line.toLowerCase().includes(q)) {
        matches.push(idx);
      }
    });
    return matches;
  }, [scriptLines, searchQuery]);

  const normalizedTestResult = useMemo(
    () => normalizarNombreEmpresa(testCompanyName),
    [testCompanyName]
  );

  const extractedTestContacts = useMemo(
    () => probarExtraccionContacto(testContactText),
    [testContactText]
  );

  const handleCopy = async (text: string, id: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => {
        setCopiedId((current) => (current === id ? null : current));
      }, 2000);
    } catch {
      const textarea = document.createElement('textarea');
      textarea.value = text;
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand('copy');
      document.body.removeChild(textarea);
      setCopiedId(id);
      window.setTimeout(() => {
        setCopiedId((current) => (current === id ? null : current));
      }, 2000);
    }
  };

  const handleDownloadPy = () => {
    const blob = new Blob([generatedScript], { type: 'text/x-python;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'scraper_directorios_rd.py';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const jumpToMarker = (marker: string) => {
    const lineIndex = scriptLines.findIndex((line) => line.includes(marker));
    if (lineIndex >= 0) {
      setActiveTab('codigo');
      setSearchQuery('');
      setSelectedLine(lineIndex + 1);
      window.setTimeout(() => {
        const el = document.getElementById(`py-line-${lineIndex + 1}`);
        el?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }, 50);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col">
      {/* Top Bar Contract: 3 zones */}
      <header className="sticky top-0 z-20 bg-white border-b border-slate-200 px-6 py-3.5 flex items-center justify-between gap-8">
        <a
          href="#top"
          onClick={(e) => {
            e.preventDefault();
            setActiveTab('codigo');
          }}
          className="text-lg font-bold tracking-tight text-slate-900 whitespace-nowrap shrink-0"
        >
          DirectorioRD
        </a>

        <nav className="hidden md:flex items-center gap-6 text-sm font-medium text-slate-600">
          <button
            type="button"
            onClick={() => setActiveTab('codigo')}
            className={`whitespace-nowrap shrink-0 transition-colors cursor-pointer ${
              activeTab === 'codigo'
                ? 'text-blue-700 underline underline-offset-8 decoration-2'
                : 'hover:text-slate-900'
            }`}
          >
            Script Python
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('instalacion')}
            className={`whitespace-nowrap shrink-0 transition-colors cursor-pointer ${
              activeTab === 'instalacion'
                ? 'text-blue-700 underline underline-offset-8 decoration-2'
                : 'hover:text-slate-900'
            }`}
          >
            Instalación
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('esquema')}
            className={`whitespace-nowrap shrink-0 transition-colors cursor-pointer ${
              activeTab === 'esquema'
                ? 'text-blue-700 underline underline-offset-8 decoration-2'
                : 'hover:text-slate-900'
            }`}
          >
            Esquema y Regex
          </button>
        </nav>

        <div className="flex items-center gap-3 shrink-0">
          <button
            type="button"
            onClick={handleDownloadPy}
            className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-700 hover:bg-blue-800 rounded-lg transition-colors whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700"
          >
            <Download className="w-4 h-4" />
            <span>Descargar .py</span>
          </button>
        </div>
      </header>

      {/* Main Workspace */}
      <div className="flex-1 w-full max-w-[1440px] mx-auto px-4 sm:px-6 py-6 grid grid-cols-1 lg:grid-cols-[280px_minmax(0,1fr)] gap-6 items-start">
        {/* Sidebar de configuración */}
        <aside className="bg-white border border-slate-200 rounded-xl p-5 space-y-6">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">Parámetros del Script</h2>
            <button
              type="button"
              onClick={() => setConfig(DEFAULT_CONFIG)}
              title="Restablecer valores por defecto"
              className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-900 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Restablecer</span>
            </button>
          </div>

          <div className="space-y-3 border-t border-slate-100 pt-4">
            <p className="text-xs font-medium text-slate-500">Fuentes públicas</p>
            <label className="flex items-center justify-between gap-3 text-sm text-slate-800 cursor-pointer">
              <span>ACOPROVI</span>
              <input
                type="checkbox"
                checked={config.includeAcoprovi}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, includeAcoprovi: e.target.checked }))
                }
                className="h-4 w-4 rounded border-slate-300 text-blue-700 focus:ring-blue-700"
              />
            </label>
            <label className="flex items-center justify-between gap-3 text-sm text-slate-800 cursor-pointer">
              <span>Pro Consumidor</span>
              <input
                type="checkbox"
                checked={config.includeProConsumidor}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, includeProConsumidor: e.target.checked }))
                }
                className="h-4 w-4 rounded border-slate-300 text-blue-700 focus:ring-blue-700"
              />
            </label>
          </div>

          <div className="space-y-3 border-t border-slate-100 pt-4">
            <p className="text-xs font-medium text-slate-500">Evasión y enriquecimiento</p>
            <label className="flex items-center justify-between gap-3 text-sm text-slate-800 cursor-pointer">
              <span>Modo Headless</span>
              <input
                type="checkbox"
                checked={config.headless}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, headless: e.target.checked }))
                }
                className="h-4 w-4 rounded border-slate-300 text-blue-700 focus:ring-blue-700"
              />
            </label>
            <label className="flex items-center justify-between gap-3 text-sm text-slate-800 cursor-pointer">
              <span>Visita secundaria Contacto</span>
              <input
                type="checkbox"
                checked={config.enableEnrichment}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, enableEnrichment: e.target.checked }))
                }
                className="h-4 w-4 rounded border-slate-300 text-blue-700 focus:ring-blue-700"
              />
            </label>

            <div className="grid grid-cols-2 gap-3 pt-1">
              <div>
                <label
                  htmlFor="min-delay"
                  className="block text-xs text-slate-600 mb-1"
                >
                  Pausa mín (s)
                </label>
                <input
                  id="min-delay"
                  type="number"
                  min={0.5}
                  max={10}
                  step={0.5}
                  value={config.minDelay}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      minDelay: parseFloat(e.target.value) || 2.0,
                    }))
                  }
                  className="w-full px-2.5 py-1.5 text-sm font-mono tabular-nums border border-slate-200 rounded-md focus:outline-none focus:border-blue-700"
                />
              </div>
              <div>
                <label
                  htmlFor="max-delay"
                  className="block text-xs text-slate-600 mb-1"
                >
                  Pausa máx (s)
                </label>
                <input
                  id="max-delay"
                  type="number"
                  min={1}
                  max={20}
                  step={0.5}
                  value={config.maxDelay}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      maxDelay: parseFloat(e.target.value) || 5.0,
                    }))
                  }
                  className="w-full px-2.5 py-1.5 text-sm font-mono tabular-nums border border-slate-200 rounded-md focus:outline-none focus:border-blue-700"
                />
              </div>
            </div>
          </div>

          <div className="space-y-3 border-t border-slate-100 pt-4">
            <p className="text-xs font-medium text-slate-500">Archivos de salida</p>
            <div>
              <label htmlFor="db-path" className="block text-xs text-slate-600 mb-1">
                Base SQLite
              </label>
              <input
                id="db-path"
                type="text"
                value={config.dbPath}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, dbPath: e.target.value }))
                }
                className="w-full px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>
            <div>
              <label htmlFor="xlsx-path" className="block text-xs text-slate-600 mb-1">
                Archivo Excel
              </label>
              <input
                id="xlsx-path"
                type="text"
                value={config.excelPath}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, excelPath: e.target.value }))
                }
                className="w-full px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>
            <div>
              <label htmlFor="csv-path" className="block text-xs text-slate-600 mb-1">
                Archivo CSV
              </label>
              <input
                id="csv-path"
                type="text"
                value={config.csvPath}
                onChange={(e) =>
                  setConfig((prev) => ({ ...prev, csvPath: e.target.value }))
                }
                className="w-full px-2.5 py-1.5 text-xs font-mono border border-slate-200 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>
          </div>

          <div className="border-t border-slate-100 pt-4 space-y-2">
            <p className="text-xs font-medium text-slate-500">Ir a sección del código</p>
            <div className="flex flex-col gap-1">
              {CODE_SECTIONS.map((sec) => (
                <button
                  key={sec.marker}
                  type="button"
                  onClick={() => jumpToMarker(sec.marker)}
                  className="text-left text-xs text-slate-600 hover:text-blue-700 py-1 px-2 rounded hover:bg-slate-50 transition-colors truncate cursor-pointer"
                >
                  {sec.label}
                </button>
              ))}
            </div>
          </div>
        </aside>

        {/* Main Content Viewport */}
        <main className="min-w-0 space-y-5">
          {/* Context Header explaining why preview was previously empty & key metrics */}
          <section className="bg-white border border-slate-200 rounded-xl p-6">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="space-y-1.5 max-w-2xl">
                <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 text-balance">
                  Extractor de Directorios de Constructoras y Promotoras RD
                </h1>
                <p className="text-sm text-slate-600 leading-relaxed">
                  El código solicitado es un script de Python para terminal (Playwright + BeautifulSoup + SQLite), por lo que anteriormente el visor web estaba vacío. Desde aquí puedes ajustar parámetros, copiar el código completo o descargar <span className="font-mono text-slate-800">scraper_directorios_rd.py</span> listo para ejecutar.
                </p>
              </div>
              <div className="flex items-center gap-3 shrink-0">
                <button
                  type="button"
                  onClick={() => handleCopy(generatedScript, 'full-script')}
                  className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 rounded-lg transition-colors whitespace-nowrap shrink-0 cursor-pointer"
                >
                  {copiedId === 'full-script' ? (
                    <>
                      <Check className="w-4 h-4 text-emerald-600" />
                      <span>Copiado</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-4 h-4" />
                      <span>Copiar script</span>
                    </>
                  )}
                </button>
              </div>
            </div>

            <div className="mt-5 pt-4 border-t border-slate-100 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 tabular-nums">
              <span>{scriptLines.length} líneas de Python</span>
              <span aria-hidden="true">·</span>
              <span>Viewport 1920×1080</span>
              <span aria-hidden="true">·</span>
              <span>Pausa {config.minDelay.toFixed(1)}–{config.maxDelay.toFixed(1)} s</span>
              <span aria-hidden="true">·</span>
              <span>Deduplicación SQLite por nombre normalizado</span>
            </div>
          </section>

          {/* Mobile Tabs Switcher */}
          <div className="flex md:hidden items-center gap-1 p-1 bg-slate-200/70 rounded-lg">
            <button
              type="button"
              onClick={() => setActiveTab('codigo')}
              className={`flex-1 px-3 py-2 text-xs font-medium rounded-md whitespace-nowrap transition-colors cursor-pointer ${
                activeTab === 'codigo'
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600'
              }`}
            >
              Script Python
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('instalacion')}
              className={`flex-1 px-3 py-2 text-xs font-medium rounded-md whitespace-nowrap transition-colors cursor-pointer ${
                activeTab === 'instalacion'
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600'
              }`}
            >
              Instalación
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('esquema')}
              className={`flex-1 px-3 py-2 text-xs font-medium rounded-md whitespace-nowrap transition-colors cursor-pointer ${
                activeTab === 'esquema'
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600'
              }`}
            >
              Esquema
            </button>
          </div>

          {/* Tab 1: Script Python */}
          {activeTab === 'codigo' && (
            <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
              <div className="px-4 py-3 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-slate-50/60">
                <div className="flex items-center gap-2 text-sm font-medium text-slate-800">
                  <FileCode2 className="w-4 h-4 text-blue-700" />
                  <span className="font-mono">scraper_directorios_rd.py</span>
                </div>

                <div className="relative w-full sm:w-72">
                  <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Buscar función, selector o regex..."
                    className="w-full pl-9 pr-3 py-1.5 text-xs bg-white border border-slate-200 rounded-md focus:outline-none focus:border-blue-700"
                  />
                </div>
              </div>

              {filteredLineIndices && filteredLineIndices.length === 0 ? (
                <div className="p-10 text-center space-y-2">
                  <p className="text-sm font-medium text-slate-800">
                    No se encontraron coincidencias para "{searchQuery}"
                  </p>
                  <button
                    type="button"
                    onClick={() => setSearchQuery('')}
                    className="text-xs font-medium text-blue-700 hover:underline cursor-pointer"
                  >
                    Limpiar búsqueda
                  </button>
                </div>
              ) : (
                <div className="bg-slate-950 text-slate-100 overflow-auto max-h-[640px] text-xs leading-5 font-mono">
                  <table className="w-full border-collapse">
                    <tbody>
                      {(filteredLineIndices ?? scriptLines.map((_, idx) => idx)).map(
                        (idx) => {
                          const lineNumber = idx + 1;
                          const isHighlighted = selectedLine === lineNumber;
                          return (
                            <tr
                              key={lineNumber}
                              id={`py-line-${lineNumber}`}
                              className={
                                isHighlighted
                                  ? 'bg-blue-900/40'
                                  : 'hover:bg-slate-900/80'
                              }
                            >
                              <td className="select-none text-right pr-4 pl-4 py-0.5 text-slate-500 tabular-nums w-12 border-r border-slate-800/80">
                                {lineNumber}
                              </td>
                              <td className="pl-4 pr-6 py-0.5 whitespace-pre text-slate-100">
                                {scriptLines[idx] || ' '}
                              </td>
                            </tr>
                          );
                        }
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {/* Tab 2: Instalación y Ejecución */}
          {activeTab === 'instalacion' && (
            <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-6">
              <div className="flex items-center gap-2.5">
                <Terminal className="w-5 h-5 text-blue-700" />
                <h2 className="text-lg font-semibold text-slate-900">
                  Guía de Instalación y Ejecución Local
                </h2>
              </div>

              <div className="divide-y divide-slate-100">
                {INSTALL_STEPS.map((item) => (
                  <div key={item.step} className="py-4 first:pt-0 last:pb-0 space-y-2">
                    <div className="flex items-baseline justify-between gap-4">
                      <h3 className="text-sm font-semibold text-slate-900">{item.step}</h3>
                      <span className="text-xs text-slate-500">{item.note}</span>
                    </div>
                    <div className="flex items-center justify-between gap-3 bg-slate-950 text-slate-100 rounded-lg px-4 py-2.5 font-mono text-xs">
                      <code className="overflow-x-auto whitespace-nowrap">
                        {item.command}
                      </code>
                      <button
                        type="button"
                        onClick={() => handleCopy(item.command, item.step)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-sans font-medium text-slate-200 bg-slate-800 hover:bg-slate-700 rounded transition-colors whitespace-nowrap shrink-0 cursor-pointer"
                      >
                        {copiedId === item.step ? (
                          <>
                            <Check className="w-3.5 h-3.5 text-emerald-400" />
                            <span>Copiado</span>
                          </>
                        ) : (
                          <>
                            <Copy className="w-3.5 h-3.5" />
                            <span>Copiar</span>
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Tab 3: Esquema SQLite y Probador en Vivo */}
          {activeTab === 'esquema' && (
            <div className="space-y-6">
              <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
                <div className="flex items-center gap-2.5">
                  <Database className="w-5 h-5 text-blue-700" />
                  <h2 className="text-lg font-semibold text-slate-900">
                    Tabla SQLite: empresas ({config.dbPath})
                  </h2>
                </div>
                <div className="overflow-x-auto border border-slate-200 rounded-lg">
                  <table className="w-full text-left border-collapse text-sm">
                    <thead className="bg-slate-50 border-b border-slate-200 text-xs text-slate-600">
                      <tr>
                        <th className="py-2.5 px-4 font-semibold">Columna</th>
                        <th className="py-2.5 px-4 font-semibold">Tipo / Restricción</th>
                        <th className="py-2.5 px-4 font-semibold">Descripción</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {SQLITE_COLUMNS.map((col) => (
                        <tr key={col.name} className="hover:bg-slate-50/70">
                          <td className="py-2.5 px-4 font-mono text-xs font-medium text-slate-900">
                            {col.name}
                          </td>
                          <td className="py-2.5 px-4 font-mono text-xs text-blue-700">
                            {col.type}
                          </td>
                          <td className="py-2.5 px-4 text-xs text-slate-600">
                            {col.detail}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-5">
                <h2 className="text-lg font-semibold text-slate-900">
                  Probador de Normalización y Regex RD
                </h2>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div className="space-y-2">
                    <label
                      htmlFor="test-company"
                      className="block text-xs font-medium text-slate-600"
                    >
                      Nombre comercial de prueba (deduplicación SQLite)
                    </label>
                    <input
                      id="test-company"
                      type="text"
                      value={testCompanyName}
                      onChange={(e) => setTestCompanyName(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:border-blue-700"
                    />
                    <div className="pt-1 text-xs text-slate-600">
                      Clave única generada:{' '}
                      <span className="font-mono font-medium text-slate-900">
                        {normalizedTestResult || 'Vacío'}
                      </span>
                    </div>
                  </div>

                  <div className="space-y-2">
                    <label
                      htmlFor="test-contact"
                      className="block text-xs font-medium text-slate-600"
                    >
                      Texto de página de Contacto (extracción 809/829/849 + email)
                    </label>
                    <input
                      id="test-contact"
                      type="text"
                      value={testContactText}
                      onChange={(e) => setTestContactText(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:border-blue-700"
                    />
                    <div className="pt-1 text-xs text-slate-600 space-y-1">
                      <div>
                        Emails:{' '}
                        <span className="font-mono text-slate-900">
                          {extractedTestContacts.emails.length > 0
                            ? extractedTestContacts.emails.join(', ')
                            : 'No disponible'}
                        </span>
                      </div>
                      <div>
                        Teléfonos RD:{' '}
                        <span className="font-mono text-slate-900">
                          {extractedTestContacts.telefonos.length > 0
                            ? extractedTestContacts.telefonos.join(', ')
                            : 'No disponible'}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
