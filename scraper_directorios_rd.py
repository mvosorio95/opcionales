"""
================================================================================
EXTRACTOR Y ENRIQUECEDOR DE DIRECTORIOS DE CONSTRUCTORAS Y PROMOTORAS (RD)
Fuentes: ACOPROVI (https://acoprovi.org/) y Pro Consumidor (https://proconsumidor.gob.do/)
================================================================================

INSTRUCCIONES DE INSTALACIÓN DE DEPENDENCIAS:
--------------------------------------------
1. Se recomienda crear un entorno virtual (opcional pero recomendado):
   python -m venv venv
   source venv/bin/activate      # En Linux / macOS
   venv\\Scripts\\activate       # En Windows

2. Instalar las librerías de Python necesarias:
   pip install playwright beautifulsoup4 pandas openpyxl requests

3. Instalar los binarios del navegador Chromium para Playwright:
   playwright install chromium

4. (Solo Linux si faltan librerías del sistema):
   playwright install-deps chromium

5. Ejecutar el script:
   python scraper_directorios_rd.py
================================================================================
"""

from __future__ import annotations

import logging
import random
import re
import sqlite3
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import (
    Browser,
    BrowserContext,
    ElementHandle,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

# ==============================================================================
# CONFIGURACIÓN GLOBAL Y CONSTANTES
# ==============================================================================

VALOR_NO_DISPONIBLE = "No disponible"

DB_PATH = "directorios_rd.db"
EXCEL_OUTPUT_PATH = "Directorio_Gremios_RD.xlsx"
CSV_OUTPUT_PATH = "Directorio_Gremios_RD.csv"

ACOPROVI_BASE_URL = "https://acoprovi.org/"
PROCONSUMIDOR_BASE_URL = "https://proconsumidor.gob.do/"

# Expresiones regulares solicitadas para enriquecimiento y extracción
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", re.IGNORECASE)
PHONE_RD_REGEX = re.compile(r"(?:809|829|849)[-\s]?\d{3}[-\s]?\d{4}")

# Lista de User-Agents reales para rotación y evasión de bloqueos
USER_AGENTS: List[str] = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
]

# Extensiones o dominios de correo falsos positivos frecuentes en HTML/JS
INVALID_EMAIL_SUFFIXES = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".css",
    ".js",
    ".woff",
    ".woff2",
)
INVALID_EMAIL_DOMAINS = (
    "example.com",
    "domain.com",
    "email.com",
    "sentry.io",
    "wixpress.com",
    "wordpress.org",
    "w3.org",
)

# Configuración de logging en consola
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("ScraperDirectoriosRD")


# ==============================================================================
# MODELO DE DATOS
# ==============================================================================


@dataclass
class EmpresaRecord:
    nombre_comercial: str = VALOR_NO_DISPONIBLE
    razon_social: str = VALOR_NO_DISPONIBLE
    telefono: str = VALOR_NO_DISPONIBLE
    email: str = VALOR_NO_DISPONIBLE
    direccion: str = VALOR_NO_DISPONIBLE
    sitio_web: str = VALOR_NO_DISPONIBLE
    categoria: str = VALOR_NO_DISPONIBLE
    fuente: str = VALOR_NO_DISPONIBLE
    url_ficha: str = VALOR_NO_DISPONIBLE
    nombre_normalizado: str = field(init=False)

    def __post_init__(self) -> None:
        self.nombre_comercial = limpiar_texto(self.nombre_comercial) or VALOR_NO_DISPONIBLE
        self.razon_social = limpiar_texto(self.razon_social) or VALOR_NO_DISPONIBLE
        self.telefono = limpiar_texto(self.telefono) or VALOR_NO_DISPONIBLE
        self.email = limpiar_texto(self.email) or VALOR_NO_DISPONIBLE
        self.direccion = limpiar_texto(self.direccion) or VALOR_NO_DISPONIBLE
        self.sitio_web = limpiar_url(self.sitio_web)
        self.categoria = limpiar_texto(self.categoria) or VALOR_NO_DISPONIBLE
        self.fuente = limpiar_texto(self.fuente) or VALOR_NO_DISPONIBLE
        self.url_ficha = limpiar_url(self.url_ficha)

        base_name = (
            self.nombre_comercial
            if self.nombre_comercial != VALOR_NO_DISPONIBLE
            else self.razon_social
        )
        self.nombre_normalizado = normalizar_nombre_empresa(base_name)


# ==============================================================================
# FUNCIONES UTILITARIAS DE LIMPIEZA, NORMALIZACIÓN Y EXTRACCIÓN REGEX
# ==============================================================================


def pausa_aleatoria(min_sec: float = 2.0, max_sec: float = 5.0) -> None:
    """Introduce una pausa aleatoria entre peticiones para evitar bloqueos por rate-limiting."""
    delay = random.uniform(min_sec, max_sec)
    logger.debug("Pausa anti-bloqueo de %.2f segundos...", delay)
    time.sleep(delay)


def obtener_user_agent() -> str:
    """Retorna un User-Agent real aleatorio."""
    return random.choice(USER_AGENTS)


def limpiar_texto(texto: Optional[str]) -> str:
    """Normaliza espacios en blanco y caracteres de control."""
    if not texto:
        return ""
    limpio = re.sub(r"\s+", " ", str(texto)).strip()
    return limpio


def limpiar_url(url: Optional[str]) -> str:
    """Valida y normaliza URLs descartando valores vacíos o esquemas inválidos."""
    if not url:
        return VALOR_NO_DISPONIBLE
    url_limpia = url.strip()
    if not url_limpia or url_limpia.startswith(("javascript:", "mailto:", "tel:", "#")):
        return VALOR_NO_DISPONIBLE
    if not url_limpia.startswith(("http://", "https://")):
        if "." in url_limpia and " " not in url_limpia:
            url_limpia = f"https://{url_limpia}"
        else:
            return VALOR_NO_DISPONIBLE
    return url_limpia


def normalizar_nombre_empresa(nombre: str) -> str:
    """
    Normaliza el nombre de la empresa para usar como clave única en SQLite:
    - Convierte a MAYÚSCULAS.
    - Remueve tildes/diacríticos.
    - Elimina tipos societarios dominicanos/internacionales (S.R.L., S.A., E.I.R.L., etc.).
    - Limpia signos de puntuación y espacios múltiples.
    """
    if not nombre or nombre == VALOR_NO_DISPONIBLE:
        return ""

    # Remover acentos manteniendo ASCII base
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", nombre) if not unicodedata.combining(c)
    )
    texto = sin_acentos.upper().strip()

    # Eliminar formas societarias comunes (con o sin puntos/comas)
    patron_sociedades = (
        r"(?:,?\s*\b(?:"
        r"S\.?\s*R\.?\s*L\.?|"
        r"S\.?\s*A\.?\s*S\.?|"
        r"S\.?\s*A\.?|"
        r"E\.?\s*I\.?\s*R\.?\s*L\.?|"
        r"C\.?\s*POR\s*A\.?|"
        r"C\.?\s*X\.?\s*A\.?|"
        r"INC\.?|"
        r"CORP\.?|"
        r"LLC"
        r")\b\.?)+"
    )
    texto = re.sub(patron_sociedades, " ", texto, flags=re.IGNORECASE)

    # Eliminar caracteres no alfanuméricos salvo espacios y &
    texto = re.sub(r"[^A-Z0-9\s&]", " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto


def extraer_emails_de_texto(texto: str) -> List[str]:
    """Extrae correos electrónicos válidos usando regex y filtra falsos positivos."""
    if not texto:
        return []
    encontrados = EMAIL_REGEX.findall(texto)
    validos: List[str] = []
    vistos: Set[str] = set()

    for email in encontrados:
        email_lower = email.lower().strip(".,;:()[]<>\"'")
        if email_lower.endswith(INVALID_EMAIL_SUFFIXES):
            continue
        dominio = email_lower.split("@")[-1]
        if any(dominio == d or dominio.endswith(f".{d}") for d in INVALID_EMAIL_DOMAINS):
            continue
        if email_lower not in vistos:
            vistos.add(email_lower)
            validos.append(email_lower)

    return validos


def extraer_telefonos_rd_de_texto(texto: str) -> List[str]:
    """Extrae teléfonos de República Dominicana (809, 829, 849) con formato homogéneo."""
    if not texto:
        return []
    encontrados = PHONE_RD_REGEX.findall(texto)
    normalizados: List[str] = []
    vistos: Set[str] = set()

    for tel in encontrados:
        digitos = re.sub(r"\D", "", tel)
        if len(digitos) == 10 and digitos[:3] in ("809", "829", "849"):
            formateado = f"{digitos[:3]}-{digitos[3:6]}-{digitos[6:]}"
            if formateado not in vistos:
                vistos.add(formateado)
                normalizados.append(formateado)

    return normalizados


def extraer_direccion_de_texto(texto: str) -> str:
    """Heurística para detectar líneas con direcciones físicas dominicanas."""
    if not texto:
        return VALOR_NO_DISPONIBLE
    patrones_dir = re.compile(
        r"(?:Av\.|Avenida|Calle|C/|Autopista|Carretera|Torre|Plaza|Edificio|Suite|Local|Piso|"
        r"Ensanche|Sector|Santo Domingo|Santiago|Punta Cana|Bávaro|La Romana|República Dominicana)",
        re.IGNORECASE,
    )
    for linea in re.split(r"[\n\r|•]+", texto):
        linea_limpia = limpiar_texto(linea)
        if 12 <= len(linea_limpia) <= 220 and patrones_dir.search(linea_limpia):
            return linea_limpia
    return VALOR_NO_DISPONIBLE


# ==============================================================================
# CAPA DE PERSISTENCIA SQLITE Y EXPORTACIÓN
# ==============================================================================


class DirectorioDatabase:
    """Gestiona almacenamiento SQLite con deduplicación por nombre normalizado."""

    def __init__(self, db_path: str = DB_PATH) -> None:
        self.db_path = db_path
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._inicializar_esquema()

    def _inicializar_esquema(self) -> None:
        with self.conn:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS empresas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre_normalizado TEXT NOT NULL UNIQUE,
                    nombre_comercial TEXT NOT NULL,
                    razon_social TEXT NOT NULL,
                    telefono TEXT NOT NULL,
                    email TEXT NOT NULL,
                    direccion TEXT NOT NULL,
                    sitio_web TEXT NOT NULL,
                    categoria TEXT NOT NULL,
                    fuente TEXT NOT NULL,
                    url_ficha TEXT NOT NULL,
                    fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_nombre_norm ON empresas(nombre_normalizado)"
            )

    @staticmethod
    def _preferir_valido(actual: str, nuevo: str) -> str:
        """Mantiene el dato válido existente o lo enriquece si el nuevo trae información real."""
        if actual and actual != VALOR_NO_DISPONIBLE:
            return actual
        if nuevo and nuevo != VALOR_NO_DISPONIBLE:
            return nuevo
        return VALOR_NO_DISPONIBLE

    @staticmethod
    def _combinar_fuentes(actual: str, nueva: str) -> str:
        partes = {p.strip() for p in f"{actual}|{nueva}".split("|") if p.strip() and p.strip() != VALOR_NO_DISPONIBLE}
        return " | ".join(sorted(partes)) if partes else VALOR_NO_DISPONIBLE

    def guardar_empresa(self, empresa: EmpresaRecord) -> str:
        """
        Inserta o actualiza/enriquece una empresa sin duplicar registros.
        Retorna: 'inserted', 'updated' o 'skipped'.
        """
        if not empresa.nombre_normalizado:
            logger.warning(
                "Registro omitido por no tener un nombre comercial/razón social válido: %s",
                empresa,
            )
            return "skipped"

        cur = self.conn.cursor()
        cur.execute(
            "SELECT * FROM empresas WHERE nombre_normalizado = ?",
            (empresa.nombre_normalizado,),
        )
        existente = cur.fetchone()

        if existente is None:
            with self.conn:
                self.conn.execute(
                    """
                    INSERT INTO empresas (
                        nombre_normalizado, nombre_comercial, razon_social,
                        telefono, email, direccion, sitio_web, categoria, fuente, url_ficha
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        empresa.nombre_normalizado,
                        empresa.nombre_comercial,
                        empresa.razon_social,
                        empresa.telefono,
                        empresa.email,
                        empresa.direccion,
                        empresa.sitio_web,
                        empresa.categoria,
                        empresa.fuente,
                        empresa.url_ficha,
                    ),
                )
            return "inserted"

        # Enriquecer registro existente solo con campos faltantes
        nombre_comercial = self._preferir_valido(existente["nombre_comercial"], empresa.nombre_comercial)
        razon_social = self._preferir_valido(existente["razon_social"], empresa.razon_social)
        telefono = self._preferir_valido(existente["telefono"], empresa.telefono)
        email = self._preferir_valido(existente["email"], empresa.email)
        direccion = self._preferir_valido(existente["direccion"], empresa.direccion)
        sitio_web = self._preferir_valido(existente["sitio_web"], empresa.sitio_web)
        categoria = self._preferir_valido(existente["categoria"], empresa.categoria)
        url_ficha = self._preferir_valido(existente["url_ficha"], empresa.url_ficha)
        fuente = self._combinar_fuentes(existente["fuente"], empresa.fuente)

        with self.conn:
            self.conn.execute(
                """
                UPDATE empresas
                SET nombre_comercial = ?,
                    razon_social = ?,
                    telefono = ?,
                    email = ?,
                    direccion = ?,
                    sitio_web = ?,
                    categoria = ?,
                    fuente = ?,
                    url_ficha = ?,
                    fecha_actualizacion = CURRENT_TIMESTAMP
                WHERE nombre_normalizado = ?
                """,
                (
                    nombre_comercial,
                    razon_social,
                    telefono,
                    email,
                    direccion,
                    sitio_web,
                    categoria,
                    fuente,
                    url_ficha,
                    empresa.nombre_normalizado,
                ),
            )
        return "updated"

    def exportar_resultados(
        self,
        excel_path: str = EXCEL_OUTPUT_PATH,
        csv_path: str = CSV_OUTPUT_PATH,
    ) -> int:
        """Exporta la tabla completa a Excel (.xlsx) y CSV (.csv)."""
        query = """
            SELECT
                id AS ID,
                nombre_normalizado AS Nombre_Normalizado,
                nombre_comercial AS Nombre_Comercial,
                razon_social AS Razon_Social,
                telefono AS Telefono,
                email AS Email,
                direccion AS Direccion,
                sitio_web AS Sitio_Web,
                categoria AS Categoria,
                fuente AS Fuente,
                url_ficha AS URL_Ficha,
                fecha_actualizacion AS Fecha_Actualizacion
            FROM empresas
            ORDER BY nombre_comercial ASC
        """
        df = pd.read_sql_query(query, self.conn)

        # Exportar a CSV con UTF-8 BOM para compatibilidad directa con Excel
        df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        logger.info("Exportación CSV completada: %s (%d registros)", csv_path, len(df))

        # Exportar a Excel con ajuste automático de ancho de columnas
        with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Directorio_RD")
            worksheet = writer.sheets["Directorio_RD"]
            for col_cells in worksheet.columns:
                max_len = 0
                col_letter = col_cells[0].column_letter
                for cell in col_cells:
                    val = str(cell.value or "")
                    if len(val) > max_len:
                        max_len = len(val)
                worksheet.column_dimensions[col_letter].width = min(max_len + 4, 60)

        logger.info("Exportación Excel completada: %s (%d registros)", excel_path, len(df))
        return len(df)

    def cerrar(self) -> None:
        self.conn.close()


# ==============================================================================
# MÓDULO DE ENRIQUECIMIENTO SECUNDARIO (REQUESTS + BEAUTIFULSOUP + REGEX)
# ==============================================================================


class EnriquecedorContacto:
    """
    Realiza visitas secundarias ligeras mediante requests + re a fichas internas
    o páginas de Contacto de los sitios web corporativos cuando faltan datos.
    """

    def __init__(self, timeout: int = 12) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        # Cache en memoria para no visitar el mismo dominio repetidamente
        self._cache_web: Dict[str, Tuple[Optional[str], Optional[str], Optional[str]]] = {}

    def _get_html(self, url: str) -> Optional[str]:
        headers = {
            "User-Agent": obtener_user_agent(),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "es-DO,es;q=0.9,en;q=0.8",
        }
        try:
            resp = self.session.get(url, headers=headers, timeout=self.timeout, allow_redirects=True)
            if resp.status_code >= 400:
                logger.warning("HTTP %s al consultar URL secundaria %s", resp.status_code, url)
                return None
            content_type = resp.headers.get("Content-Type", "").lower()
            if "text/html" not in content_type and "application/xhtml" not in content_type:
                return None
            return resp.text
        except requests.RequestException as exc:
            logger.warning("No se pudo acceder a la URL secundaria %s: %s", url, exc)
            return None

    @staticmethod
    def _buscar_url_contacto(soup: BeautifulSoup, base_url: str) -> Optional[str]:
        keywords = ("contacto", "contact", "contactenos", "contáctenos", "ubicacion", "nosotros")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            texto = limpiar_texto(a.get_text()).lower()
            if any(k in href.lower() or k in texto for k in keywords):
                cand = limpiar_url(urljoin(base_url, href))
                if cand != VALOR_NO_DISPONIBLE:
                    return cand
        return None

    @staticmethod
    def _extraer_datos_de_html(html: str, base_url: str) -> Dict[str, str]:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()

        texto_visible = soup.get_text(separator="\n")

        # Priorizar enlaces mailto: y tel: antes de buscar en el texto libre
        emails: List[str] = []
        telefonos: List[str] = []
        sitio_externo = VALOR_NO_DISPONIBLE

        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.lower().startswith("mailto:"):
                emails.extend(extraer_emails_de_texto(href))
            elif href.lower().startswith("tel:"):
                telefonos.extend(extraer_telefonos_rd_de_texto(href))
            elif href.startswith(("http://", "https://")):
                netloc_base = urlparse(base_url).netloc.lower()
                netloc_link = urlparse(href).netloc.lower()
                redes_sociales = ("facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "youtube.com", "wa.me")
                if (
                    sitio_externo == VALOR_NO_DISPONIBLE
                    and netloc_link
                    and netloc_link != netloc_base
                    and not any(rs in netloc_link for rs in redes_sociales)
                ):
                    sitio_externo = href

        if not emails:
            emails = extraer_emails_de_texto(texto_visible)
        if not telefonos:
            telefonos = extraer_telefonos_rd_de_texto(texto_visible)

        direccion = extraer_direccion_de_texto(texto_visible)

        return {
            "email": emails[0] if emails else VALOR_NO_DISPONIBLE,
            "telefono": telefonos[0] if telefonos else VALOR_NO_DISPONIBLE,
            "direccion": direccion,
            "sitio_externo": sitio_externo,
        }

    def enriquecer(self, empresa: EmpresaRecord) -> EmpresaRecord:
        """
        Si faltan teléfono, email o dirección, consulta la ficha interna (si existe)
        y/o el sitio web corporativo + su página de Contacto.
        """
        necesita_email = empresa.email == VALOR_NO_DISPONIBLE
        necesita_tel = empresa.telefono == VALOR_NO_DISPONIBLE
        necesita_dir = empresa.direccion == VALOR_NO_DISPONIBLE
        necesita_web = empresa.sitio_web == VALOR_NO_DISPONIBLE

        if not (necesita_email or necesita_tel or necesita_dir or necesita_web):
            return empresa

        # 1. Visita a ficha interna del directorio si existe
        if empresa.url_ficha != VALOR_NO_DISPONIBLE:
            pausa_aleatoria(1.0, 2.2)
            html_ficha = self._get_html(empresa.url_ficha)
            if html_ficha:
                datos_ficha = self._extraer_datos_de_html(html_ficha, empresa.url_ficha)
                if empresa.email == VALOR_NO_DISPONIBLE:
                    empresa.email = datos_ficha["email"]
                if empresa.telefono == VALOR_NO_DISPONIBLE:
                    empresa.telefono = datos_ficha["telefono"]
                if empresa.direccion == VALOR_NO_DISPONIBLE:
                    empresa.direccion = datos_ficha["direccion"]
                if empresa.sitio_web == VALOR_NO_DISPONIBLE:
                    empresa.sitio_web = datos_ficha["sitio_externo"]

        # 2. Visita secundaria al sitio web propio + página de Contacto
        if empresa.sitio_web != VALOR_NO_DISPONIBLE and (
            empresa.email == VALOR_NO_DISPONIBLE
            or empresa.telefono == VALOR_NO_DISPONIBLE
            or empresa.direccion == VALOR_NO_DISPONIBLE
        ):
            dominio_key = empresa.sitio_web.lower()
            if dominio_key in self._cache_web:
                c_email, c_tel, c_dir = self._cache_web[dominio_key]
                if empresa.email == VALOR_NO_DISPONIBLE and c_email:
                    empresa.email = c_email
                if empresa.telefono == VALOR_NO_DISPONIBLE and c_tel:
                    empresa.telefono = c_tel
                if empresa.direccion == VALOR_NO_DISPONIBLE and c_dir:
                    empresa.direccion = c_dir
                return empresa

            pausa_aleatoria(1.5, 3.0)
            html_home = self._get_html(empresa.sitio_web)
            found_email = VALOR_NO_DISPONIBLE
            found_tel = VALOR_NO_DISPONIBLE
            found_dir = VALOR_NO_DISPONIBLE

            if html_home:
                datos_home = self._extraer_datos_de_html(html_home, empresa.sitio_web)
                found_email = datos_home["email"]
                found_tel = datos_home["telefono"]
                found_dir = datos_home["direccion"]

                # Si aún falta email o teléfono, visitar página de Contacto
                if found_email == VALOR_NO_DISPONIBLE or found_tel == VALOR_NO_DISPONIBLE:
                    soup_home = BeautifulSoup(html_home, "html.parser")
                    url_contacto = self._buscar_url_contacto(soup_home, empresa.sitio_web)
                    candidatas_contacto = []
                    if url_contacto:
                        candidatas_contacto.append(url_contacto)
                    else:
                        candidatas_contacto.extend([
                            urljoin(empresa.sitio_web, "/contacto"),
                            urljoin(empresa.sitio_web, "/contact"),
                        ])

                    for cand_url in candidatas_contacto[:2]:
                        pausa_aleatoria(1.0, 2.0)
                        html_contacto = self._get_html(cand_url)
                        if not html_contacto:
                            continue
                        datos_c = self._extraer_datos_de_html(html_contacto, cand_url)
                        if found_email == VALOR_NO_DISPONIBLE:
                            found_email = datos_c["email"]
                        if found_tel == VALOR_NO_DISPONIBLE:
                            found_tel = datos_c["telefono"]
                        if found_dir == VALOR_NO_DISPONIBLE:
                            found_dir = datos_c["direccion"]
                        if found_email != VALOR_NO_DISPONIBLE and found_tel != VALOR_NO_DISPONIBLE:
                            break

            self._cache_web[dominio_key] = (found_email, found_tel, found_dir)

            if empresa.email == VALOR_NO_DISPONIBLE and found_email != VALOR_NO_DISPONIBLE:
                empresa.email = found_email
            if empresa.telefono == VALOR_NO_DISPONIBLE and found_tel != VALOR_NO_DISPONIBLE:
                empresa.telefono = found_tel
            if empresa.direccion == VALOR_NO_DISPONIBLE and found_dir != VALOR_NO_DISPONIBLE:
                empresa.direccion = found_dir

        return empresa


# ==============================================================================
# SCRAPER PLAYWRIGHT BASE CON EVASIÓN DE BLOQUEOS
# ==============================================================================


def crear_contexto_playwright(browser: Browser) -> BrowserContext:
    """Crea un contexto de navegador con viewport 1920x1080 y User-Agent rotado."""
    ua = obtener_user_agent()
    context = browser.new_context(
        user_agent=ua,
        viewport={"width": 1920, "height": 1080},
        locale="es-DO",
        timezone_id="America/Santo_Domingo",
        extra_http_headers={
            "Accept-Language": "es-DO,es;q=0.9,en-US;q=0.8,en;q=0.7",
            "DNT": "1",
        },
        ignore_https_errors=True,
    )
    # Ocultar propiedad navigator.webdriver para reducir detección de automatización
    context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
    )
    return context


def esperar_dom_listo(page: Page, selectores_candidatos: List[str], timeout_ms: int = 15000) -> Optional[str]:
    """
    Espera explícitamente a que al menos uno de los selectores candidatos aparezca en el DOM.
    Evita esperas fijas arbitrarias.
    """
    combinado = ", ".join(selectores_candidatos)
    try:
        page.wait_for_selector(combinado, state="attached", timeout=timeout_ms)
        for sel in selectores_candidatos:
            if page.locator(sel).count() > 0:
                return sel
    except PlaywrightTimeoutError:
        logger.warning(
            "Timeout (%dms) esperando selectores: %s en %s",
            timeout_ms,
            combinado,
            page.url,
        )
    return None


def parsear_tarjeta_generica(html_fragmento: str, base_url: str, fuente: str, categoria_default: str) -> EmpresaRecord:
    """
    Extrae campos de una tarjeta o fila HTML usando múltiples estrategias CSS y fallback Regex
    para tolerar cambios de diseño sin detener la ejecución.
    """
    soup = BeautifulSoup(html_fragmento, "html.parser")
    texto_completo = soup.get_text(separator="\n")

    # 1. Nombre Comercial
    nombre = VALOR_NO_DISPONIBLE
    selectores_titulo = [
        "h1", "h2", "h3", "h4",
        ".company-name", ".member-name", ".title", ".card-title",
        ".nombre", ".empresa", "[class*='name']", "[class*='title']", "strong",
    ]
    for sel in selectores_titulo:
        el = soup.select_one(sel)
        if el:
            txt = limpiar_texto(el.get_text())
            if txt and len(txt) >= 2:
                nombre = txt
                break

    if nombre == VALOR_NO_DISPONIBLE:
        logger.warning("[%s] No se detectó selector estándar de nombre en tarjeta.", fuente)
        primera_linea = next((limpiar_texto(l) for l in texto_completo.splitlines() if len(limpiar_texto(l)) > 2), "")
        if primera_linea:
            nombre = primera_linea

    # 2. Razón Social (si está explicitada)
    razon_social = VALOR_NO_DISPONIBLE
    match_rs = re.search(
        r"(?:Raz[oó]n\s+Social|Nombre\s+Legal|Denominaci[oó]n)\s*[:\-]\s*([^\n\r]+)",
        texto_completo,
        re.IGNORECASE,
    )
    if match_rs:
        razon_social = limpiar_texto(match_rs.group(1))

    # 3. Categoría
    categoria = categoria_default
    for sel in (".category", ".categoria", ".badge", ".tag", ".member-type", "[class*='categ']", "[class*='type']"):
        el = soup.select_one(sel)
        if el:
            txt = limpiar_texto(el.get_text())
            if txt and txt.lower() != nombre.lower():
                categoria = txt
                break
    match_cat = re.search(r"(?:Categor[ií]a|Tipo\s+de\s+Socio|Actividad)\s*[:\-]\s*([^\n\r]+)", texto_completo, re.IGNORECASE)
    if match_cat:
        categoria = limpiar_texto(match_cat.group(1))

    # 4. Teléfono, Email y Enlaces (Sitio Web / Ficha Interna)
    emails = []
    telefonos = []
    sitio_web = VALOR_NO_DISPONIBLE
    url_ficha = VALOR_NO_DISPONIBLE
    base_domain = urlparse(base_url).netloc.lower()

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.lower().startswith("mailto:"):
            emails.extend(extraer_emails_de_texto(href))
        elif href.lower().startswith("tel:"):
            telefonos.extend(extraer_telefonos_rd_de_texto(href))
        else:
            abs_url = limpiar_url(urljoin(base_url, href))
            if abs_url == VALOR_NO_DISPONIBLE:
                continue
            link_domain = urlparse(abs_url).netloc.lower()
            redes = ("facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "youtube.com", "wa.me")
            if link_domain == base_domain:
                if url_ficha == VALOR_NO_DISPONIBLE and abs_url.rstrip("/") != base_url.rstrip("/"):
                    url_ficha = abs_url
            elif not any(r in link_domain for r in redes):
                if sitio_web == VALOR_NO_DISPONIBLE:
                    sitio_web = abs_url

    if not emails:
        emails = extraer_emails_de_texto(texto_completo)
    if not telefonos:
        telefonos = extraer_telefonos_rd_de_texto(texto_completo)

    email = emails[0] if emails else VALOR_NO_DISPONIBLE
    telefono = telefonos[0] if telefonos else VALOR_NO_DISPONIBLE

    # 5. Dirección
    direccion = VALOR_NO_DISPONIBLE
    for sel in (".address", ".direccion", "[class*='address']", "[class*='direc']", "[class*='location']"):
        el = soup.select_one(sel)
        if el:
            txt = limpiar_texto(el.get_text())
            if txt:
                direccion = txt
                break
    if direccion == VALOR_NO_DISPONIBLE:
        direccion = extraer_direccion_de_texto(texto_completo)

    # Advertencias por campos faltantes críticos
    if telefono == VALOR_NO_DISPONIBLE:
        logger.warning("[%s] Campo 'Teléfono' faltante para '%s' -> Asignado '%s'", fuente, nombre, VALOR_NO_DISPONIBLE)
    if email == VALOR_NO_DISPONIBLE:
        logger.warning("[%s] Campo 'Email' faltante para '%s' -> Asignado '%s'", fuente, nombre, VALOR_NO_DISPONIBLE)

    return EmpresaRecord(
        nombre_comercial=nombre,
        razon_social=razon_social,
        telefono=telefono,
        email=email,
        direccion=direccion,
        sitio_web=sitio_web,
        categoria=categoria,
        fuente=fuente,
        url_ficha=url_ficha,
    )


# ==============================================================================
# SCRAPER 1: ACOPROVI (https://acoprovi.org/)
# ==============================================================================


def descubrir_url_directorio_acoprovi(page: Page) -> str:
    """
    Navega a la portada de ACOPROVI y detecta automáticamente el enlace al
    directorio de socios/miembros. Si no lo encuentra en menú, prueba rutas comunes.
    """
    logger.info("Accediendo a ACOPROVI: %s", ACOPROVI_BASE_URL)
    try:
        page.goto(ACOPROVI_BASE_URL, wait_until="domcontentloaded", timeout=30000)
        esperar_dom_listo(page, ["nav a", "header a", "body"], timeout_ms=10000)
    except Exception as exc:
        logger.warning("Error cargando portada de ACOPROVI: %s", exc)
        return ACOPROVI_BASE_URL

    palabras_clave = ("directorio", "socios", "miembros", "asociados", "afiliados")
    enlaces = page.locator("a[href]")
    total = min(enlaces.count(), 150)

    for i in range(total):
        try:
            a = enlaces.nth(i)
            href = (a.get_attribute("href") or "").strip()
            texto = limpiar_texto(a.inner_text()).lower()
            if any(k in href.lower() or k in texto for k in palabras_clave):
                if "afiliacion" in href.lower() or "solicitud" in href.lower() or "formulario" in href.lower():
                    continue
                candidata = urljoin(ACOPROVI_BASE_URL, href)
                logger.info("Sección de miembros/socios detectada en ACOPROVI: %s", candidata)
                return candidata
        except Exception:
            continue

    # Rutas fallback comunes en WordPress / sitios gremiales
    rutas_fallback = [
        "https://acoprovi.org/socios/",
        "https://acoprovi.org/directorio/",
        "https://acoprovi.org/miembros/",
        "https://acoprovi.org/directorio-de-socios/",
    ]
    for ruta in rutas_fallback:
        try:
            pausa_aleatoria(1.5, 2.5)
            resp = page.goto(ruta, wait_until="domcontentloaded", timeout=15000)
            if resp and resp.status < 400:
                logger.info("Ruta de directorio ACOPROVI resuelta por fallback: %s", ruta)
                return ruta
        except Exception:
            continue

    logger.warning("No se encontró una subpágina dedicada; se intentará extraer desde la URL actual de ACOPROVI.")
    return ACOPROVI_BASE_URL


def manejar_scroll_infinito(page: Page, selector_items: str, max_scrolls: int = 15) -> None:
    """Realiza scroll progresivo hasta que no carguen nuevos elementos en el DOM."""
    conteo_previo = page.locator(selector_items).count()
    for intento in range(max_scrolls):
        page.evaluate("window.scrollTo(0, document.body.scrollHeight);")
        pausa_aleatoria(2.0, 3.5)
        try:
            page.wait_for_load_state("networkidle", timeout=5000)
        except PlaywrightTimeoutError:
            pass
        conteo_nuevo = page.locator(selector_items).count()
        logger.debug("Scroll infinito %d/%d -> elementos: %d -> %d", intento + 1, max_scrolls, conteo_previo, conteo_nuevo)
        if conteo_nuevo <= conteo_previo:
            break
        conteo_previo = conteo_nuevo


def buscar_boton_siguiente(page: Page) -> Optional[ElementHandle]:
    """Detecta botones o enlaces de paginación 'Siguiente' o 'Cargar más'."""
    selectores_siguiente = [
        "a.next",
        "a.next.page-numbers",
        "li.next > a",
        "a[rel='next']",
        "button[aria-label*='Siguiente' i]",
        "a[aria-label*='Siguiente' i]",
        "button:has-text('Siguiente')",
        "a:has-text('Siguiente')",
        "button:has-text('Next')",
        "a:has-text('Next')",
        "button:has-text('Cargar más')",
        "a:has-text('Cargar más')",
        "button:has-text('Ver más')",
    ]
    for sel in selectores_siguiente:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible():
                clases = (loc.get_attribute("class") or "").lower()
                disabled = loc.get_attribute("disabled")
                if "disabled" not in clases and disabled is None:
                    return loc.element_handle()
        except Exception:
            continue
    return None


def scrape_acoprovi(browser: Browser) -> List[EmpresaRecord]:
    """Extrae todos los miembros del directorio público de ACOPROVI manejando paginación y scroll."""
    registros: List[EmpresaRecord] = []
    vistos_en_sesion: Set[str] = set()
    context = crear_contexto_playwright(browser)
    page = context.new_page()

    selectores_tarjetas = [
        ".member-card",
        ".socio-card",
        ".directory-item",
        ".company-card",
        ".elementor-post",
        "article.post",
        ".wp-block-post",
        ".card",
        "table tbody tr",
    ]

    try:
        url_dir = descubrir_url_directorio_acoprovi(page)
        if page.url.rstrip("/") != url_dir.rstrip("/"):
            pausa_aleatoria(2.0, 4.0)
            page.goto(url_dir, wait_until="domcontentloaded", timeout=30000)

        pagina_actual = 1
        max_paginas = 50

        while pagina_actual <= max_paginas:
            logger.info("[ACOPROVI] Procesando página %d (%s)...", pagina_actual, page.url)
            selector_activo = esperar_dom_listo(page, selectores_tarjetas, timeout_ms=15000)

            if not selector_activo:
                logger.warning("[ACOPROVI] No se detectaron tarjetas con selectores conocidos en %s", page.url)
                break

            # Intentar scroll infinito por si la página carga elementos dinámicamente al bajar
            manejar_scroll_infinito(page, selector_activo, max_scrolls=8)

            elementos = page.locator(selector_activo)
            total_elementos = elementos.count()
            logger.info("[ACOPROVI] Encontrados %d elementos candidatos con selector '%s'", total_elementos, selector_activo)

            nuevos_en_pagina = 0
            for idx in range(total_elementos):
                try:
                    html_item = elementos.nth(idx).evaluate("el => el.outerHTML")
                    empresa = parsear_tarjeta_generica(
                        html_item,
                        base_url=page.url,
                        fuente="ACOPROVI",
                        categoria_default="Constructora / Promotora (ACOPROVI)",
                    )
                    if empresa.nombre_normalizado and empresa.nombre_normalizado not in vistos_en_sesion:
                        vistos_en_sesion.add(empresa.nombre_normalizado)
                        registros.append(empresa)
                        nuevos_en_pagina += 1
                except Exception as exc:
                    logger.warning("[ACOPROVI] Error parseando tarjeta #%d: %s", idx + 1, exc)
                    continue

            logger.info("[ACOPROVI] Registros nuevos capturados en página %d: %d", pagina_actual, nuevos_en_pagina)

            # Verificar paginación hacia adelante
            boton_next = buscar_boton_siguiente(page)
            if not boton_next:
                logger.info("[ACOPROVI] Fin de paginación detectado.")
                break

            pausa_aleatoria(2.0, 5.0)
            try:
                url_antes = page.url
                boton_next.click()
                try:
                    page.wait_for_load_state("networkidle", timeout=10000)
                except PlaywrightTimeoutError:
                    pass
                # Si es paginación AJAX sin cambio de URL, esperar brevemente al DOM actualizado
                if page.url == url_antes and nuevos_en_pagina == 0:
                    logger.info("[ACOPROVI] Paginación sin nuevos resultados; finalizando ciclo.")
                    break
                pagina_actual += 1
            except Exception as exc:
                logger.warning("[ACOPROVI] Error avanzando a página siguiente: %s", exc)
                break

    except Exception as exc:
        logger.error("[ACOPROVI] Fallo inesperado durante el scraping: %s", exc)
    finally:
        context.close()

    return registros


# ==============================================================================
# SCRAPER 2: PRO CONSUMIDOR - REGISTRO PÚBLICO INMOBILIARIO / CONSTRUCCIÓN
# ==============================================================================


def descubrir_url_proconsumidor(page: Page) -> str:
    """
    Navega al portal de Pro Consumidor y busca el Registro de Proveedores del
    Sector Inmobiliario y de Construcción.
    """
    logger.info("Accediendo a Pro Consumidor: %s", PROCONSUMIDOR_BASE_URL)
    try:
        page.goto(PROCONSUMIDOR_BASE_URL, wait_until="domcontentloaded", timeout=30000)
        esperar_dom_listo(page, ["nav a", "header a", "body"], timeout_ms=10000)
    except Exception as exc:
        logger.warning("Error cargando portada de Pro Consumidor: %s", exc)

    palabras_clave = ("inmobiliario", "construccion", "construcción", "constructoras", "proveedores")
    enlaces = page.locator("a[href]")
    total = min(enlaces.count(), 200)

    for i in range(total):
        try:
            a = enlaces.nth(i)
            href = (a.get_attribute("href") or "").strip()
            texto = limpiar_texto(a.inner_text()).lower()
            if any(k in href.lower() or k in texto for k in palabras_clave):
                if "inmobiliario" in href.lower() or "inmobiliario" in texto or "construc" in texto:
                    candidata = urljoin(PROCONSUMIDOR_BASE_URL, href)
                    logger.info("Registro inmobiliario detectado en Pro Consumidor: %s", candidata)
                    return candidata
        except Exception:
            continue

    rutas_fallback = [
        "https://proconsumidor.gob.do/registro-de-proveedores-del-sector-inmobiliario-y-de-construccion/",
        "https://proconsumidor.gob.do/registro-inmobiliario/",
        "https://proconsumidor.gob.do/proveedores-inmobiliarios/",
    ]
    for ruta in rutas_fallback:
        try:
            pausa_aleatoria(1.5, 2.5)
            resp = page.goto(ruta, wait_until="domcontentloaded", timeout=15000)
            if resp and resp.status < 400:
                logger.info("Ruta de Pro Consumidor resuelta por fallback: %s", ruta)
                return ruta
        except Exception:
            continue

    logger.warning("No se resolvió una subpágina específica en Pro Consumidor; usando URL base.")
    return PROCONSUMIDOR_BASE_URL


def parsear_fila_tabla_proconsumidor(html_tr: str, headers: List[str], base_url: str) -> EmpresaRecord:
    """Parsea una fila <tr> de tabla pública (ej. DataTables) mapeando columnas dinámicamente."""
    soup = BeautifulSoup(html_tr, "html.parser")
    celdas = soup.find_all(["td", "th"])
    if not celdas:
        return parsear_tarjeta_generica(html_tr, base_url, "PRO_CONSUMIDOR", "Registro Inmobiliario (Pro Consumidor)")

    valores = [limpiar_texto(c.get_text(" ")) for c in celdas]
    texto_fila = " | ".join(valores)

    nombre = VALOR_NO_DISPONIBLE
    razon_social = VALOR_NO_DISPONIBLE
    telefono = VALOR_NO_DISPONIBLE
    email = VALOR_NO_DISPONIBLE
    direccion = VALOR_NO_DISPONIBLE
    sitio_web = VALOR_NO_DISPONIBLE
    categoria = "Registro Inmobiliario (Pro Consumidor)"

    # Mapeo por encabezados si existen
    for idx, val in enumerate(valores):
        if not val:
            continue
        col_name = headers[idx].lower() if idx < len(headers) else ""
        if any(k in col_name for k in ("nombre", "empresa", "proveedor", "comercial")):
            if nombre == VALOR_NO_DISPONIBLE:
                nombre = val
        elif any(k in col_name for k in ("razón", "razon", "social", "legal")):
            razon_social = val
        elif any(k in col_name for k in ("tel", "contacto", "phone")):
            tels = extraer_telefonos_rd_de_texto(val)
            telefono = tels[0] if tels else val
        elif any(k in col_name for k in ("correo", "email", "mail")):
            ems = extraer_emails_de_texto(val)
            email = ems[0] if ems else val
        elif any(k in col_name for k in ("direc", "ubicac", "domicilio")):
            direccion = val
        elif any(k in col_name for k in ("web", "sitio", "url", "página", "pagina")):
            sitio_web = limpiar_url(val)
        elif any(k in col_name for k in ("tipo", "categor", "actividad", "sector")):
            categoria = val

    # Fallback posicional y regex si la tabla no tiene encabezados estándar
    if nombre == VALOR_NO_DISPONIBLE and valores:
        nombre = next((v for v in valores if len(v) > 2 and not v.isdigit()), VALOR_NO_DISPONIBLE)
    if telefono == VALOR_NO_DISPONIBLE:
        tels = extraer_telefonos_rd_de_texto(texto_fila)
        if tels:
            telefono = tels[0]
    if email == VALOR_NO_DISPONIBLE:
        ems = extraer_emails_de_texto(texto_fila)
        if ems:
            email = ems[0]
    if direccion == VALOR_NO_DISPONIBLE:
        direccion = extraer_direccion_de_texto(texto_fila)

    # Extraer posibles enlaces en la fila
    url_ficha = VALOR_NO_DISPONIBLE
    for a in soup.find_all("a", href=True):
        href = limpiar_url(urljoin(base_url, a["href"]))
        if href != VALOR_NO_DISPONIBLE:
            if urlparse(href).netloc.lower() == urlparse(base_url).netloc.lower():
                url_ficha = href
            elif sitio_web == VALOR_NO_DISPONIBLE:
                sitio_web = href

    if telefono == VALOR_NO_DISPONIBLE:
        logger.warning("[PRO_CONSUMIDOR] Campo 'Teléfono' faltante para '%s' -> Asignado '%s'", nombre, VALOR_NO_DISPONIBLE)
    if email == VALOR_NO_DISPONIBLE:
        logger.warning("[PRO_CONSUMIDOR] Campo 'Email' faltante para '%s' -> Asignado '%s'", nombre, VALOR_NO_DISPONIBLE)

    return EmpresaRecord(
        nombre_comercial=nombre,
        razon_social=razon_social,
        telefono=telefono,
        email=email,
        direccion=direccion,
        sitio_web=sitio_web,
        categoria=categoria,
        fuente="PRO_CONSUMIDOR",
        url_ficha=url_ficha,
    )


def scrape_pro_consumidor(browser: Browser) -> List[EmpresaRecord]:
    """Extrae empresas constructoras/inmobiliarias registradas en Pro Consumidor."""
    registros: List[EmpresaRecord] = []
    vistos_en_sesion: Set[str] = set()
    context = crear_contexto_playwright(browser)
    page = context.new_page()

    selectores_registro = [
        "table.dataTable tbody tr",
        "table tbody tr",
        ".provider-card",
        ".registro-item",
        ".card",
        ".elementor-post",
        "article",
    ]

    try:
        url_reg = descubrir_url_proconsumidor(page)
        if page.url.rstrip("/") != url_reg.rstrip("/"):
            pausa_aleatoria(2.0, 4.0)
            page.goto(url_reg, wait_until="domcontentloaded", timeout=30000)

        # Si existe un botón de búsqueda/consulta vacío para listar todos los proveedores, activarlo
        for sel_btn in ("button:has-text('Buscar')", "button:has-text('Consultar')", "input[type='submit']"):
            try:
                btn = page.locator(sel_btn).first
                if btn.count() > 0 and btn.is_visible():
                    # Solo presionar si aún no hay tabla cargada
                    if page.locator("table tbody tr").count() == 0:
                        btn.click()
                        pausa_aleatoria(2.0, 3.5)
                    break
            except Exception:
                continue

        pagina_actual = 1
        max_paginas = 60

        while pagina_actual <= max_paginas:
            logger.info("[PRO_CONSUMIDOR] Procesando página %d (%s)...", pagina_actual, page.url)
            selector_activo = esperar_dom_listo(page, selectores_registro, timeout_ms=15000)

            if not selector_activo:
                logger.warning("[PRO_CONSUMIDOR] No se detectaron registros visibles en %s", page.url)
                break

            es_tabla = "tr" in selector_activo
            headers_tabla: List[str] = []
            if es_tabla:
                try:
                    th_locs = page.locator("table thead th")
                    headers_tabla = [limpiar_texto(th_locs.nth(i).inner_text()) for i in range(th_locs.count())]
                except Exception:
                    headers_tabla = []

            elementos = page.locator(selector_activo)
            total = elementos.count()
            logger.info("[PRO_CONSUMIDOR] Encontrados %d elementos con selector '%s'", total, selector_activo)

            nuevos_en_pagina = 0
            for idx in range(total):
                try:
                    html_item = elementos.nth(idx).evaluate("el => el.outerHTML")
                    if es_tabla:
                        empresa = parsear_fila_tabla_proconsumidor(html_item, headers_tabla, page.url)
                    else:
                        empresa = parsear_tarjeta_generica(
                            html_item,
                            base_url=page.url,
                            fuente="PRO_CONSUMIDOR",
                            categoria_default="Registro Inmobiliario (Pro Consumidor)",
                        )

                    if empresa.nombre_normalizado and empresa.nombre_normalizado not in vistos_en_sesion:
                        vistos_en_sesion.add(empresa.nombre_normalizado)
                        registros.append(empresa)
                        nuevos_en_pagina += 1
                except Exception as exc:
                    logger.warning("[PRO_CONSUMIDOR] Error parseando registro #%d: %s", idx + 1, exc)
                    continue

            # Buscar paginación DataTables u ordinaria
            selectores_next_pc = [
                ".paginate_button.next:not(.disabled)",
                "a.paginate_button.next:not(.disabled)",
                "li.paginate_button.next:not(.disabled) a",
            ]
            boton_next = None
            for sel in selectores_next_pc:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    boton_next = loc.element_handle()
                    break
            if not boton_next:
                boton_next = buscar_boton_siguiente(page)

            if not boton_next or nuevos_en_pagina == 0:
                logger.info("[PRO_CONSUMIDOR] Fin de paginación o sin nuevos registros.")
                break

            pausa_aleatoria(2.0, 5.0)
            try:
                boton_next.click()
                try:
                    page.wait_for_load_state("networkidle", timeout=10000)
                except PlaywrightTimeoutError:
                    pass
                pagina_actual += 1
            except Exception as exc:
                logger.warning("[PRO_CONSUMIDOR] No se pudo avanzar de página: %s", exc)
                break

    except Exception as exc:
        logger.error("[PRO_CONSUMIDOR] Fallo inesperado durante el scraping: %s", exc)
    finally:
        context.close()

    return registros


# ==============================================================================
# ORQUESTACIÓN PRINCIPAL
# ==============================================================================


def ejecutar_pipeline() -> None:
    logger.info("Iniciando pipeline de extracción de directorios RD...")
    db = DirectorioDatabase(DB_PATH)
    enriquecedor = EnriquecedorContacto()
    total_registros_capturados: List[EmpresaRecord] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                ],
            )
            try:
                # 1. Extraer ACOPROVI
                registros_acoprovi = scrape_acoprovi(browser)
                logger.info("ACOPROVI finalizado: %d empresas extraídas.", len(registros_acoprovi))
                total_registros_capturados.extend(registros_acoprovi)

                pausa_aleatoria(2.0, 4.5)

                # 2. Extraer Pro Consumidor
                registros_pc = scrape_pro_consumidor(browser)
                logger.info("Pro Consumidor finalizado: %d empresas extraídas.", len(registros_pc))
                total_registros_capturados.extend(registros_pc)
            finally:
                browser.close()

        # 3. Enriquecimiento secundario y guardado deduplicado en SQLite
        stats: Dict[str, int] = {"inserted": 0, "updated": 0, "skipped": 0}
        for i, empresa in enumerate(total_registros_capturados, start=1):
            logger.info(
                "Procesando/enriqueciendo registro %d/%d: %s",
                i,
                len(total_registros_capturados),
                empresa.nombre_comercial,
            )
            try:
                empresa_enriquecida = enriquecedor.enriquecer(empresa)
                resultado = db.guardar_empresa(empresa_enriquecida)
                stats[resultado] += 1
            except Exception as exc:
                logger.warning(
                    "Error al enriquecer o guardar '%s': %s. Se continuará con el siguiente.",
                    empresa.nombre_comercial,
                    exc,
                )
                stats["skipped"] += 1

        logger.info(
            "Resumen SQLite -> Insertados: %d | Actualizados/Enriquecidos: %d | Omitidos: %d",
            stats["inserted"],
            stats["updated"],
            stats["skipped"],
        )

        # 4. Exportar resultados consolidados a Excel y CSV
        total_exportados = db.exportar_resultados(EXCEL_OUTPUT_PATH, CSV_OUTPUT_PATH)
        logger.info("Proceso finalizado exitosamente. Total único en base de datos: %d", total_exportados)

    except KeyboardInterrupt:
        logger.warning("Ejecución interrumpida manualmente por el usuario. Exportando datos recolectados hasta el momento...")
        db.exportar_resultados(EXCEL_OUTPUT_PATH, CSV_OUTPUT_PATH)
    finally:
        db.cerrar()


if __name__ == "__main__":
    ejecutar_pipeline()
