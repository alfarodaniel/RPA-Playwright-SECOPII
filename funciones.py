"""
Automatizar SECOP II con Playwright
Funciones comunes para los robots (versión Playwright de funciones.py de version_python)
"""
# Cargar librerías
import csv
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path
import sys

from pandas import read_csv

URL_SECOP = 'https://community.secop.gov.co/'

# Carpeta donde están este archivo, parametros.csv y la base de datos
# CARPETA_BASE = Path(__file__).resolve().parent
if getattr(sys, 'frozen', False):
    CARPETA_BASE = Path(sys.executable).resolve().parent
else:
    CARPETA_BASE = Path(__file__).resolve().parent

log = logging.getLogger('robot')


class PasoFallido(Exception):
    """Se lanza cuando un paso no se puede completar. El robot pasa al siguiente contrato."""


# ---------------------------------------------------------------------------
# Configuración y bitácora
# ---------------------------------------------------------------------------

# Configura el log en consola y en log.txt (UTF-8, con fecha y hora en cada línea)
def configurar_log(archivo='log.txt'):
    formato = logging.Formatter('%(asctime)s %(levelname)s %(message)s', '%Y-%m-%d %H:%M:%S')
    log.setLevel(logging.INFO)
    log.handlers.clear()
    for manejador in (logging.StreamHandler(), logging.FileHandler(CARPETA_BASE / archivo, encoding='utf-8')):
        manejador.setFormatter(formato)
        log.addHandler(manejador)


# Lee 'parametros.csv' y devuelve el diccionario de configuración.
# Usuario y contraseña se pueden tomar de las variables de entorno SECOP_USER y SECOP_PASSWORD
# para no tenerlos en el CSV. Si no existen, se usan los del CSV.
def parametros(archivo='parametros.csv'):
    log.info('Cargando %s', archivo)
    df = read_csv(CARPETA_BASE / archivo, dtype=str)
    params = dict(zip(df['parametro'], df['valor']))

    variables = {
        'repositorio': normalizar_ruta(params.get('repositorio', '')),
        'espera': int(params.get('espera') or 10),
        # Tiempo máximo (segundos) para cada clic o escritura. Opcional en parametros.csv
        'timeout_accion': int(params.get('timeout_accion') or 30),
        # Mostrar el navegador (no) u ocultarlo (si). Opcional en parametros.csv
        'oculto': str(params.get('oculto', 'no')).strip().lower() in ('si', 'sí', 'true', '1'),
        'usuario': params.get('usuario', ''),
        'user': os.environ.get('SECOP_USER') or params.get('user'),
        'password': os.environ.get('SECOP_PASSWORD') or params.get('password'),
        'base': params.get('base'),
        'contrato': '',
    }
    if not variables['user'] or not variables['password']:
        raise SystemExit('Falta el usuario o la contraseña de SECOP II (parametros.csv o SECOP_USER / SECOP_PASSWORD)')
    return variables


# Quita las barras invertidas duplicadas de las rutas escritas en el CSV (C:\\Mis Documentos\\...)
def normalizar_ruta(ruta):
    return re.sub(r'\\+', r'\\', str(ruta or ''))


# Agrega una fila a historico.csv: robot, usuario, contrato, fecha, mensaje
def mensaje(variables, texto, repositorio=''):
    ruta = Path(repositorio) / 'historico.csv' if repositorio else CARPETA_BASE / 'historico.csv'
    try:
        with open(ruta, 'a', newline='', encoding='utf-8') as archivo:
            csv.writer(archivo).writerow([
                variables['robot'],
                variables['usuario'],
                variables['contrato'],
                datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                texto,
            ])
    except OSError as error:
        log.warning('No se pudo escribir en %s: %s', ruta, error)


# Agrega una fila a resultados_<robot>.csv con el estado final de cada contrato
def registrar_resultado(variables, proceso, estado, detalle=''):
    ruta = CARPETA_BASE / f"resultados_{variables['robot']}.csv"
    nuevo = not ruta.exists()
    with open(ruta, 'a', newline='', encoding='utf-8') as archivo:
        escritor = csv.writer(archivo)
        if nuevo:
            escritor.writerow(['fecha', 'proceso', 'estado', 'detalle'])
        escritor.writerow([datetime.now().strftime('%Y-%m-%d %H:%M:%S'), proceso, estado, detalle])


# Guarda una captura de pantalla de la página para revisar un error
def captura(page, nombre):
    carpeta = CARPETA_BASE / 'capturas'
    carpeta.mkdir(exist_ok=True)
    nombre = re.sub(r'[^\w\-]+', '_', nombre)
    ruta = carpeta / f"{nombre}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    try:
        page.screenshot(path=str(ruta), full_page=True)
        log.info('Captura guardada: %s', ruta)
    except Exception as error:  # la captura nunca debe detener el robot
        log.warning('No se pudo guardar la captura: %s', error)


# ---------------------------------------------------------------------------
# Selectores
# ---------------------------------------------------------------------------

# Convierte un identificador al estilo TagUI en un selector de Playwright:
# - XPath ('//*[@id="x"]') o CSS explícito ('#x', 'css=...') se usan tal cual
# - un nombre simple ('btnConfirmGen') busca por id o por name
def sel(identificador):
    if identificador.startswith(('/', '(', 'xpath=', 'css=', 'text=', '#', '[')):
        return identificador
    return f'[id="{identificador}"], [name="{identificador}"]'


# Localizador del primer elemento que coincide (dentro de la página o de un iframe)
def L(contexto, identificador):
    return contexto.locator(sel(identificador)).first


# Contexto de un iframe por su id o name (equivalente a r.frame('...'))
def frame(page, nombre):
    return page.frame_locator(f'iframe[id="{nombre}"], iframe[name="{nombre}"]').first


# ---------------------------------------------------------------------------
# Acciones
# ---------------------------------------------------------------------------

# Pausa fija. Se deja solo donde SECOP necesita terminar su JavaScript.
def pausa(segundos):
    time.sleep(segundos)


# Verifica si un elemento existe sin esperar (equivalente a r.present)
def presente(contexto, identificador):
    return contexto.locator(sel(identificador)).count() > 0


# Lee el texto o el valor de un elemento (equivalente a r.read). Devuelve '' si no existe.
def leer(contexto, identificador):
    elemento = L(contexto, identificador)
    if elemento.count() == 0:
        return ''
    etiqueta = elemento.evaluate('e => e.tagName').lower()
    if etiqueta in ('input', 'textarea', 'select'):
        return elemento.input_value().strip()
    return elemento.inner_text().strip()


# Clic con espera automática a que el elemento esté visible y habilitado
def clic(contexto, identificador):
    L(contexto, identificador).click()


# Escribe un texto borrando antes el contenido (equivalente a r.type con [clear]).
# Se escribe tecla por tecla para que SECOP dispare sus validaciones y autocompletados.
def escribir(contexto, identificador, texto, enter=False):
    elemento = L(contexto, identificador)
    elemento.click()
    elemento.fill('')
    if elemento.input_value():
        elemento.press('End')
        for _ in range(len(elemento.input_value())):
            elemento.press('Backspace')
    elemento.press_sequentially(str(texto), delay=20)
    if enter:
        elemento.press('Enter')


# Espera hasta 'espera' segundos a que exista un objeto (equivalente a esperar() de version_python).
# - reintento: elemento al que se le da clic si el objeto aún no aparece (botón o stepCircle)
# - obligatorio: si es True y el objeto no aparece, lanza PasoFallido; si es False, devuelve False
def esperar(contexto, variables, objeto, descripcion='', reintento=None, obligatorio=True):
    buscado = contexto.locator(sel(objeto)).first
    for intento in range(1, variables['espera'] + 1):
        try:
            buscado.wait_for(state='attached', timeout=1000)
            return True
        except Exception:
            pass
        if reintento:
            try:
                L(contexto, reintento).click(timeout=2000)
            except Exception:
                pass
        log.info('%s esperando %s', intento, descripcion)

    log.warning('No se encontró %s', descripcion)
    mensaje(variables, 'No se encuentra ' + descripcion)
    if obligatorio:
        raise PasoFallido('No se encuentra ' + descripcion)
    return False


# Abre una pestaña del menú izquierdo del contrato (stepCircle_N) y espera a que quede seleccionada
def abrir_paso(page, variables, numero, descripcion):
    clic(page, f'stepCircle_{numero}')
    esperar(page, variables,
            f'//*[@id="stepCircleSelected_{numero}"][@class="MainColor4 circle22 Black stepOn"]',
            descripcion, reintento=f'stepCircle_{numero}')


# ---------------------------------------------------------------------------
# Navegador y sesión
# ---------------------------------------------------------------------------

# Abre el navegador. Usa Google Chrome instalado; si no está, usa el Chromium de Playwright.
def abrir_navegador(playwright, variables):
    opciones = {'headless': variables['oculto'], 'args': ['--start-maximized'], 'chromium_sandbox': True}
    perfil = str(CARPETA_BASE / 'perfil_chrome')
    try:
        contexto = playwright.chromium.launch_persistent_context(perfil, channel='chrome', no_viewport=True, locale='es-CO', **opciones)
    except Exception:
        contexto = playwright.chromium.launch_persistent_context(perfil, no_viewport=True, locale='es-CO', **opciones)
    navegador = contexto
    page = contexto.pages[0] if contexto.pages else contexto.new_page()
    page.set_default_timeout(variables['timeout_accion'] * 1000)

    # Aceptar automáticamente las ventanas de confirmación del navegador (alert/confirm)
    def aceptar_dialogo(dialogo):
        log.info('Ventana del navegador: %s', dialogo.message)
        dialogo.accept()
    page.on('dialog', aceptar_dialogo)
    return navegador, page


# Inicia sesión en SECOP II
def iniciar(page, variables):
    for intento in range(1, 4):
        try:
            page.goto(URL_SECOP, timeout=180000, wait_until='domcontentloaded')
            break
        except Exception as e:
            log.info('SECOP no respondió (intento %s de 3): %s', intento, e)
            if intento == 3:
                raise
            time.sleep(30)
    esperar(page, variables, '//*[@id="btnLoginButton"]', 'Botón Iniciar Sesión')
    escribir(page, '//*[@id="txtUserName"]', variables['user'])  # Celda 'Nombre de usuario'
    L(page, '//*[@id="txtPassword"]').fill(variables['password'])  # Celda 'Contraseña'
    clic(page, '//*[@id="btnLoginButton"]')  # Botón 'Iniciar Sesión'
    page.wait_for_load_state()

    # Validar si aparece mensaje informativo
    if esperar(page, variables, 'btnAcknowledgeGen', 'Mensaje informativo', obligatorio=False):
        clic(page, 'btnAcknowledgeGen')
    log.info('Sesión iniciada')


# Cierra sesión en SECOP II
def cerrar(page):
    log.info('Cerrar sesión')
    try:
        clic(page, '//*[@id="userImage"]/img')  # Imagen usuario
        clic(page, '//*[@id="logOut"]')  # Opción Salir
    except Exception as error:
        log.warning('No se pudo cerrar sesión: %s', error)


# Busca el proceso y entra al contrato (contratos > 0) o al proceso (contratos = 0)
def acceder_contrato(page, proceso, variables, contratos=1):
    esperar(page, variables, '//*[@value="Procesos"]', 'Paso 0: Menú desplegable Procesos')
    clic(page, '//*[@value="Procesos"]')  # Menú Procesos
    esperar(page, variables, '//*[@id="lnkSubItem6"]', 'Paso 0: Submenú Procesos de la Entidad Estatal')
    clic(page, '//*[@id="lnkSubItem6"]')  # Submenú Procesos de la Entidad Estatal
    esperar(page, variables, 'txtSimpleSearchInput', 'Paso 0: Campo Búsqueda avanzada')
    clic(page, 'lnkAdvancedSearchLink')  # Enlace Búsqueda avanzada

    flecha = '//*[@id="selFilteringStatesSel_msdd"]//*[@class="ddArrow arrowoff"]'
    esperar(page, variables, flecha, 'Paso 0: Menú desplegable Mis procesos')
    pausa(3)  # la lista desplegable de SECOP tarda en activarse
    clic(page, flecha)  # Menú desplegable Mis procesos
    esperar(page, variables, '//*[@id="selFilteringStatesSel_child"]/ul/li[1]', 'Paso 0: Seleccionar Todos')
    clic(page, '//*[@id="selFilteringStatesSel_child"]/ul/li[1]')  # Seleccionar Todos

    escribir(page, 'txtReferenceTextbox', proceso, enter=True)  # Campo Referencia
    escribir(page, '//*[@id="dtmbCreateDateFromBox_txt"]', '01/01/2023')  # Campo Fecha de creación desde
    clic(page, 'btnSearchButton')  # Botón Buscar

    titulo = f'//*[@title="{proceso}"]'
    esperar(page, variables, titulo, 'Paso 0: Titulo proceso')
    clic(page, titulo)  # Seleccionar el proceso
    if contratos > 0:
        esperar(page, variables, 'incBuyerDossierDetaillnkBuyerDossierDetailLink', 'Paso 0: Boton Detalle')
        clic(page, 'lnkProcurementContractViewLink_0')  # Referencia del contrato
    else:
        esperar(page, variables, '//*[@id="incBuyerDossierDetaillnkRequestReference"]', 'Paso 0: Enlace contrato')
        clic(page, '//*[@id="incBuyerDossierDetaillnkRequestReference"]')  # Enlace proceso


# Anexa un documento en SECOP II.
# 'abrir' es la acción que abre la ventana ANEXAR DOCUMENTO (por ejemplo, el clic en 'Anexar nuevo documento').
# El archivo se toma de <repositorio>\documentos\<documento>.
def anexar_documento(page, variables, documento, abrir):
    ruta = Path(variables['repositorio']) / 'documentos' / str(documento)
    if not ruta.is_file():
        raise PasoFallido(f'No existe el documento {ruta}')

    # Ventana emergente ANEXAR DOCUMENTO (equivalente a r.popup('DocumentAlternateUpload'))
    with page.context.expect_page(timeout=variables['timeout_accion'] * 1000) as nueva:
        abrir()
    popup = nueva.value
    popup.wait_for_load_state()
    popup.set_default_timeout(variables['timeout_accion'] * 1000)
    if 'DocumentAlternateUpload' not in popup.url:
        log.warning('La ventana abierta no parece la de anexar documento: %s', popup.url)

    try:
        popup.locator('#divAddFilesButton').wait_for(state='visible')
        time.sleep(2)
        with popup.expect_file_chooser() as selector:
            clic(popup, 'divAddFilesButton')  # Botón Buscar documento
        selector.value.set_files(str(ruta))
        # Confirmar que el archivo quedó listado antes de anexar
        popup.locator('#tblFilesTable').get_by_text(ruta.name[:20]).first.wait_for(timeout=30000)
        clic(popup, 'btnUploadFilesButtonBottom')  # Botón Anexar
        popup.locator('//*[@id="tblFilesTable"]//*[@processed="success"]').first.wait_for(state='attached', timeout=180000)
        clic(popup, 'btnCancelBottomButtom')  # Botón Cerrar
    finally:
        if not popup.is_closed():
            try:
                popup.wait_for_event('close', timeout=5000)
            except Exception:
                popup.close()
    page.bring_to_front()
    log.info('Documento anexado: %s', ruta.name)
