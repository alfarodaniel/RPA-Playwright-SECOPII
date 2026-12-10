"""
Automatizar SECOP II modificación (versión Playwright)
Modificación de información contractual en SECOP II de la información listada en el archivo
"base_de_datos_Contratacion.xlsx". Equivale a version_python/modificacion.py (modificación_v6).

Tipos de modificación (columna TIPO_MODIFICACION):
- PRORROGA: cambia fecha de terminación y de prorrogación
- ADICION: cambia precio y agrega CDP
- ADICION - PRORROGA: ambas
"""

# Cargar librerías
from datetime import datetime

from pandas import read_excel
from playwright.sync_api import sync_playwright

from funciones import (CARPETA_BASE, URL_SECOP, PasoFallido, abrir_navegador, abrir_paso, acceder_contrato, anexar_documento,
                       captura, cerrar, clic, configurar_log, escribir, esperar, frame, iniciar, leer, log, mensaje,
                       parametros, pausa, registrar_resultado)

ROBOT = 'modificacion_v7'

PRORROGA = ['ADICION - PRORROGA', 'PRORROGA']
ADICION = ['ADICION', 'ADICION - PRORROGA']

# Selectores largos de la tabla de Bienes y Servicios
TABLA_BIENES = '//*[@id="incCatalogueItemsfltDataSheet"]/table/tbody'
BOTON_MAS_PRECIO = TABLA_BIENES + '/tr[2]/td[4]'
CAMPO_PRECIO = TABLA_BIENES + '/tr[5]/td[5]/table/tbody/tr/td/table/tbody/tr[1]/td[7]/input'


# Modifica un contrato. Lanza PasoFallido u otra excepción si algo falla.
def modificar_contrato(page, variables, fila, proceso):
    tipo = str(fila['TIPO_MODIFICACION']).strip()

    # Paso 0: Acceder al contrato
    page.goto(URL_SECOP)
    acceder_contrato(page, proceso, variables)

    # Paso 1: 8 Modificaciones del Contrato
    log.info('Paso 1: 8 Modificaciones del Contrato --- proceso %s', proceso)
    esperar(page, variables, '//*[@id="lnk_stpmStepManager9"]', 'Menú 8 Modificacione del Contrato')
    clic(page, '//*[@id="lnk_stpmStepManager9"]')  # Menú 8 Modificaciones del Contrato
    esperar(page, variables, '//*[@id="btnMakeModification"]', 'Botón Modificar')

    # Paso 2: 1 Modificación del Contrato
    log.info('Paso 2: 1 Modificación del Contrato --- proceso %s', proceso)
    estado = leer(page, '//*[@id="spnModificationStatusValue_0"]')
    if estado in ('InEdition', 'En edición'):
        log.info('Ya hay una modificación en edición, se continúa con ella')
        clic(page, '//*[@id="lnkEditLink_0"]')  # Enlace Editar
    else:
        clic(page, '//*[@id="btnMakeModification"]')  # Botón Modificar
        esperar(page, variables, 'lnkModifyContractGeneralLink', 'Enlace Modificar el contrato')
        clic(page, 'lnkModifyContractGeneralLink')  # Enlace Modificar el contrato

        # Frame TIPO DE MODIFICACION
        tipo_mod = frame(page, 'ProcurementContractModificationConfirmCreateTypeModal_iframe')
        esperar(tipo_mod, variables, 'btnConfirmGen', 'Frame TIPO DE MODIFICACION')
        clic(tipo_mod, '//*[@id="chkBypassWorkflowCheck"]')  # Check box ¿Requiere reconocimiento del proveedor?
        clic(tipo_mod, 'btnConfirmGen')  # Botón Confirmar
        page.locator('iframe[id="ProcurementContractModificationConfirmCreateTypeModal_iframe"]') \
            .wait_for(state='hidden')

    # Paso 3: 2 Información general
    if tipo in PRORROGA:
        log.info('Paso 3: 2 Información general --- proceso %s', proceso)
        abrir_paso(page, variables, 2, 'Paso 3: 2 Información general')
        escribir(page, '//*[@id="dtmbContractEnd_txt"]', fila['PRORROGA_FECHA'] + ' 23:59')  # Fecha de terminación

    # Paso 4: 3 Condiciones
    if tipo in PRORROGA:
        log.info('Paso 4: 3 Condiciones --- proceso %s', proceso)
        abrir_paso(page, variables, 3, 'Paso 4: 3 Condiciones')
        escribir(page, '//*[@id="dtmbContractRenewalDateGen_txt"]',
                 fila['PRORROGA_FECHA'] + ' 23:59')  # Fecha de notificación de prorrogación

    # Paso 5: 4 Bienes y Servicios
    if tipo in ADICION:
        log.info('Paso 5: 4 Bienes y Servicios --- proceso %s', proceso)
        abrir_paso(page, variables, 4, 'Paso 5: 4 Bienes y Servicios')
        clic(page, BOTON_MAS_PRECIO)  # Símbolo + en Incluya el precio como lo indique la Entidad Estatal
        esperar(page, variables, CAMPO_PRECIO, 'Campo Precio unitario')
        escribir(page, CAMPO_PRECIO, fila['VALOR TOTAL'])  # Campo Precio unitario

    # Paso 6: 7 Información presupuestal
    if tipo in ADICION:
        log.info('Paso 6: 7 Información presupuestal --- proceso %s', proceso)
        abrir_paso(page, variables, 7, 'Paso 6: 7 Información presupuestal')
        esperar(page, variables, 'cbxOwnResourcesAGRIValue', 'Campo Recursos Propios')
        escribir(page, 'cbxOwnResourcesAGRIValue', fila['VALOR TOTAL'])  # Campo Recursos Propios
        esperar(page, variables, '//*[@id="SIIFModal_iframe"]', 'Frame Información presupuestal',
                reintento='btnAddCode')  # Botón Agregar de CDP/Vigencias Futuras

        # Frame Información presupuestal
        siif = frame(page, 'SIIFModal_iframe')
        esperar(siif, variables, '//*[@id="rdbgOptionsToSelectRadioButton_0"]', 'Radio button CDP')
        clic(siif, '//*[@id="rdbgOptionsToSelectRadioButton_0"]')  # Radio button CDP
        escribir(siif, 'txtSIIFIntegrationItemTextbox', fila['CDP_1'])  # Campo Código
        escribir(siif, 'cbxSIIFIntegrationItemUsedValueTextbox', fila['ADICION_VALOR'])  # Campo Valor a utilizar
        escribir(siif, 'txtSIIFIntegrationItemPCICodebox', fila['CODIGO RUBRO'])  # Campo Código unidad ejecutora
        clic(siif, 'btnSIIFIntegrationItemButton')  # Botón Crear
        page.locator('iframe[id="SIIFModal_iframe"]').wait_for(state='hidden')

    # Paso 7: 1 Modificación del Contrato - documento soporte
    log.info('Paso 7: 1 Modificación del Contrato --- proceso %s', proceso)
    abrir_paso(page, variables, 1, 'Paso 7: 1 Modificación del Contrato')
    clic(page, 'cmAttachmentsOptions')  # Lista Anexar documentos

    anexar_documento(page, variables, fila['NOMBRE_DOCUMENTO'],
                     abrir=lambda: clic(page, 'linkUploadNew'))  # Item Anexar nuevo documento
    

    # Finalizar modificación
    log.info('--- Finalizar Modificacion --- proceso %s', proceso)
    esperar(page, variables, 'txaModificationPurpose', 'Campo Justificación de la modificación')
    escribir(page, 'txaModificationPurpose', 'Modificación')  # Campo Justificación de la modificación
    clic(page, 'btnOption_tbContractToolbar_Finish')  # Finalizar Modificación
    esperar(page, variables, 'chkCheckBoxAgreeTerms', 'Check box Acepto el valor del contrato')
    clic(page, 'chkCheckBoxAgreeTerms')  # Check box Acepto el valor del contrato
    pausa(1)  # SECOP habilita el botón Confirmar después de marcar la casilla
    clic(page, 'btnContractTotalValueValidationConfirmDialogModal')  # Botón Confirmar

    # Frame Confirmar
    confirmar = frame(page, 'StartApprovalSupportModal_iframe')
    esperar(confirmar, variables, '//*[@id="btnConfirmGen"]', 'Boton Confirmar')
    clic(confirmar, '//*[@id="btnConfirmGen"]')  # Botón Confirmar

    # Verificar que la ventana de confirmación se cerró
    try:
        page.locator('iframe[id="StartApprovalSupportModal_iframe"]').wait_for(state='hidden')
    except Exception:
        raise PasoFallido('La ventana Confirmar no se cerró después de confirmar')


def main():
    configurar_log()

    # Establecer variables de configuración
    variables = parametros()
    variables['robot'] = ROBOT

    # Cargar base de datos de contratación en solo texto
    dfbase = read_excel(CARPETA_BASE / variables['base'], dtype=str).fillna('')
    log.info('Iniciar robot %s - %s contratos', ROBOT, len(dfbase))

    exitosos, fallidos = 0, 0
    with sync_playwright() as playwright:
        # playwright = sync_playwright().start()
        navegador, page = abrir_navegador(playwright, variables)
        try:
            iniciar(page, variables)

            # Recorrer la base de datos
            for i, fila in dfbase.iterrows():
                # fila = dfbase.iloc[0]  # Para pruebas
                proceso = 'CPS-' + fila['NUMERO DE CONTRATO'] + '-' + fila['VIGENCIA']
                variables['contrato'] = proceso
                horainicio = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                log.info('Paso 0: Acceder al contrato --- proceso %s - %s %s', proceso, horainicio, '-' * 40)
                mensaje(variables, 'Paso 0: Acceder al contrato --- proceso ' + proceso + ' - ' + horainicio)

                try:
                    modificar_contrato(page, variables, fila, proceso)
                except Exception as error:
                    fallidos += 1
                    detalle = str(error).splitlines()[0]
                    log.error('Falla en el proceso %s: %s', proceso, detalle)
                    mensaje(variables, f'Falla Modificación del Contrato --- proceso {proceso} - {detalle}')
                    registrar_resultado(variables, proceso, 'FALLA', detalle)
                    captura(page, f'error_{proceso}')
                    continue

                exitosos += 1
                horafin = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                texto = 'Modificación del Contrato --- proceso ' + proceso + ' - inicio: ' + horainicio + ' - fin: ' + horafin
                log.info('Terminada %s', texto)
                mensaje(variables, 'Terminada ' + texto)
                mensaje(variables, texto, variables['repositorio'])
                registrar_resultado(variables, proceso, 'OK')

            # Cerrar sesión
            cerrar(page)
        finally:
            navegador.close()

    log.info('Cerrar robot %s - exitosos: %s, con falla: %s', ROBOT, exitosos, fallidos)


if __name__ == '__main__':
    main()
