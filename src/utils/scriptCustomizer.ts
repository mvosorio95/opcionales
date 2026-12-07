import rawScraperScript from '../../scraper_directorios_rd.py?raw';

export interface ScraperConfig {
  includeAcoprovi: boolean;
  includeProConsumidor: boolean;
  enableEnrichment: boolean;
  headless: boolean;
  minDelay: number;
  maxDelay: number;
  dbPath: string;
  excelPath: string;
  csvPath: string;
}

export const DEFAULT_CONFIG: ScraperConfig = {
  includeAcoprovi: true,
  includeProConsumidor: true,
  enableEnrichment: true,
  headless: true,
  minDelay: 2.0,
  maxDelay: 5.0,
  dbPath: 'directorios_rd.db',
  excelPath: 'Directorio_Gremios_RD.xlsx',
  csvPath: 'Directorio_Gremios_RD.csv',
};

function sanitizePyString(value: string, fallback: string): string {
  const cleaned = value.trim().replace(/["'\\\n\r]/g, '');
  return cleaned.length > 0 ? cleaned : fallback;
}

export function buildConfiguredScript(config: ScraperConfig): string {
  const dbPath = sanitizePyString(config.dbPath, DEFAULT_CONFIG.dbPath);
  const excelPath = sanitizePyString(config.excelPath, DEFAULT_CONFIG.excelPath);
  const csvPath = sanitizePyString(config.csvPath, DEFAULT_CONFIG.csvPath);

  const minDelay = Number.isFinite(config.minDelay) ? Math.max(0.5, config.minDelay) : 2.0;
  const maxDelay = Number.isFinite(config.maxDelay)
    ? Math.max(minDelay + 0.5, config.maxDelay)
    : 5.0;

  let code = rawScraperScript;

  code = code.replace(
    'DB_PATH = "directorios_rd.db"',
    `DB_PATH = "${dbPath}"`
  );
  code = code.replace(
    'EXCEL_OUTPUT_PATH = "Directorio_Gremios_RD.xlsx"',
    `EXCEL_OUTPUT_PATH = "${excelPath}"`
  );
  code = code.replace(
    'CSV_OUTPUT_PATH = "Directorio_Gremios_RD.csv"',
    `CSV_OUTPUT_PATH = "${csvPath}"`
  );
  code = code.replace(
    'def pausa_aleatoria(min_sec: float = 2.0, max_sec: float = 5.0) -> None:',
    `def pausa_aleatoria(min_sec: float = ${minDelay.toFixed(1)}, max_sec: float = ${maxDelay.toFixed(1)}) -> None:`
  );
  code = code.replace(
    /pausa_aleatoria\(2\.0,\s*5\.0\)/g,
    `pausa_aleatoria(${minDelay.toFixed(1)}, ${maxDelay.toFixed(1)})`
  );
  code = code.replace(
    'headless=True,',
    `headless=${config.headless ? 'True' : 'False'},`
  );

  if (!config.includeAcoprovi) {
    code = code.replace(
      '                # 1. Extraer ACOPROVI\n                registros_acoprovi = scrape_acoprovi(browser)\n                logger.info("ACOPROVI finalizado: %d empresas extraídas.", len(registros_acoprovi))\n                total_registros_capturados.extend(registros_acoprovi)',
      '                # 1. ACOPROVI desactivado en configuración\n                logger.info("ACOPROVI omitido según configuración.")'
    );
  }

  if (!config.includeProConsumidor) {
    code = code.replace(
      '                # 2. Extraer Pro Consumidor\n                registros_pc = scrape_pro_consumidor(browser)\n                logger.info("Pro Consumidor finalizado: %d empresas extraídas.", len(registros_pc))\n                total_registros_capturados.extend(registros_pc)',
      '                # 2. Pro Consumidor desactivado en configuración\n                logger.info("Pro Consumidor omitido según configuración.")'
    );
  }

  if (!config.enableEnrichment) {
    code = code.replace(
      '                empresa_enriquecida = enriquecedor.enriquecer(empresa)',
      '                empresa_enriquecida = empresa  # Enriquecimiento secundario desactivado'
    );
  }

  return code;
}

export function normalizarNombreEmpresa(nombre: string): string {
  const trimmed = nombre.trim();
  if (!trimmed) return '';

  const sinAcentos = trimmed
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toUpperCase()
    .trim();

  const patronSociedades =
    /(?:,?\s*\b(?:S\.?\s*R\.?\s*L\.?|S\.?\s*A\.?\s*S\.?|S\.?\s*A\.?|E\.?\s*I\.?\s*R\.?\s*L\.?|C\.?\s*POR\s*A\.?|C\.?\s*X\.?\s*A\.?|INC\.?|CORP\.?|LLC)\b\.?)+/gi;

  return sinAcentos
    .replace(patronSociedades, ' ')
    .replace(/[^A-Z0-9\s&]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

const EMAIL_RE = /[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/gi;
const PHONE_RD_RE = /(?:809|829|849)[-\s]?\d{3}[-\s]?\d{4}/g;

export function probarExtraccionContacto(texto: string): {
  emails: string[];
  telefonos: string[];
} {
  const rawEmails = texto.match(EMAIL_RE) ?? [];
  const emails = Array.from(new Set(rawEmails.map((e) => e.toLowerCase())));

  const rawPhones = texto.match(PHONE_RD_RE) ?? [];
  const telefonos = Array.from(
    new Set(
      rawPhones
        .map((p) => p.replace(/\D/g, ''))
        .filter((d) => d.length === 10)
        .map((d) => `${d.slice(0, 3)}-${d.slice(3, 6)}-${d.slice(6)}`)
    )
  );

  return { emails, telefonos };
}
