# -*- coding: utf-8 -*-
"""Administración de los RAGs de asistencia médica (base de conocimiento por
aseguradora AM). Listado + CRUD + subida de documentos (PDFs leídos con Tika)
+ acción "Construir RAG".
"""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.forms import model_to_dict
from django.http import JsonResponse
from django.shortcuts import render
from django.template.loader import get_template

from core.custom_models import FormError
from core.funciones import addData, log, paginador, secure_module, solo_administrador
from ia.forms import RagAseguradoraAMForm, DocumentoRagAseguradoraAMForm
from ia.am.rag import construir_rag_aseguradora_am, probar_conocimiento_rag
from ia.models import RagAseguradora, DocumentoRagAseguradora


@login_required
@secure_module
@solo_administrador
def ragsIAAMView(request):
    data = {
        'titulo': 'RAG de Aseguradora (Asistencia Médica)',
        'modulo': 'IA Asistencia Médica',
        'ruta': request.path,
        'fecha': str(date.today()),
    }
    addData(request, data)
    Modelo = RagAseguradora
    Formulario = RagAseguradoraAMForm

    if request.method == 'POST':
        res_json = []
        action = request.POST.get('action', '')
        # La prueba de conocimiento va FUERA del atomic: llama al LLM y puede
        # tardar segundos; dejar abierta una transacción todo ese rato bloquea
        # filas de ConsumoIA/ConversacionIA sin ninguna necesidad.
        if action == 'probar':
            try:
                from cotizador_am.funciones_publicas import empresa_actual
                rag = Modelo.objects.get(pk=int(request.POST['id']), status=True)
                resultado = probar_conocimiento_rag(
                    rag, request.POST.get('pregunta', ''), empresa_actual(request))
            except Modelo.DoesNotExist:
                resultado = {'error': True, 'message': 'El RAG no existe.'}
            except Exception as ex:
                resultado = {'error': True, 'message': 'No se pudo probar: %s' % ex}
            return JsonResponse([resultado], safe=False)
        try:
            with transaction.atomic():
                if action == 'add':
                    form = Formulario(request.POST, request=request)
                    if form.is_valid():
                        form.save()
                        messages.success(request, 'RAG registrado')
                        res_json.append({'error': False, 'reload': True})
                    else:
                        raise FormError(form)
                elif action == 'change':
                    filtro = Modelo.objects.get(pk=int(request.POST['pk']), status=True)
                    form = Formulario(request.POST, request=request, instance=filtro)
                    if form.is_valid():
                        form.save()
                        messages.success(request, 'RAG editado')
                        res_json.append({'error': False, 'reload': True})
                    else:
                        raise FormError(form)
                elif action == 'delete':
                    filtro = Modelo.objects.get(pk=int(request.POST['id']), status=True)
                    filtro.status = False
                    filtro.save()
                    messages.success(request, 'RAG eliminado')
                    res_json = {'error': False}
                elif action == 'crear_general':
                    if Modelo.objects.filter(es_general=True, status=True).exists():
                        res_json.append({'error': True, 'message': 'El RAG general ya existe.'})
                    else:
                        rag = Modelo(es_general=True)
                        rag.save(request=request)
                        messages.success(request, 'RAG general de aprendizaje (AM) creado')
                        res_json.append({'error': False, 'reload': True})
                elif action == 'crear_todos':
                    # RAG general + un RAG por cada AseguradoraAM sin RAG.
                    from cotizador_am.models import AseguradoraAM
                    creados = 0
                    if not Modelo.objects.filter(es_general=True, status=True).exists():
                        Modelo(es_general=True).save(request=request)
                        creados += 1
                    usadas = set(Modelo.objects.filter(status=True).values_list('aseguradora_id', flat=True))
                    for aseg in AseguradoraAM.objects.filter(status=True).exclude(pk__in=[x for x in usadas if x]):
                        Modelo(aseguradora=aseg).save(request=request)
                        creados += 1
                    messages.success(request, '%s RAGs AM creados. Use "Construir" en cada uno '
                                              '(embebe planes/coberturas/tarifas/dental/reglas).' % creados)
                    res_json.append({'error': False, 'reload': True})
                elif action == 'construir_todos':
                    pendientes = [r for r in Modelo.objects.filter(status=True)
                                  .select_related('aseguradora') if not r.tiene_rag()]
                    ok, errores = 0, []
                    for rag in pendientes:
                        resultado = construir_rag_aseguradora_am(rag)
                        if resultado['error']:
                            errores.append('%s: %s' % (rag, resultado['message']))
                        else:
                            ok += 1
                    mensaje = '%s RAG(s) construidos.' % ok
                    if errores:
                        mensaje += ' Fallaron %s: %s' % (len(errores), ' | '.join(errores[:3]))
                    if ok:
                        messages.success(request, mensaje)
                    res_json.append({'error': not ok and bool(errores), 'message': mensaje, 'reload': bool(ok)})
                elif action == 'construir':
                    rag = Modelo.objects.get(pk=int(request.POST['id']), status=True)
                    antes = rag.total_fragmentos
                    resultado = construir_rag_aseguradora_am(rag)
                    if not resultado['error']:
                        rag.refresh_from_db()
                        resultado.update({
                            'antes': antes, 'despues': rag.total_fragmentos,
                            'con_semantica': bool(rag.api_key_embeddings),
                            'actualizado': rag.rag_actualizado_en.strftime('%Y-%m-%d %H:%M')
                            if rag.rag_actualizado_en else '',
                        })
                        messages.success(request, resultado['message'])
                    res_json.append(resultado)
                elif action == 'add_documento':
                    rag = Modelo.objects.get(pk=int(request.POST['rag_id']), status=True)
                    archivos = request.FILES.getlist('archivo')
                    if archivos:
                        creados = 0
                        for archivo in archivos:
                            form = DocumentoRagAseguradoraAMForm(request.POST, {'archivo': archivo}, request=request)
                            if not form.is_valid():
                                raise FormError(form)
                            documento = form.save(commit=False)
                            documento.rag = rag
                            documento.save(request=request)
                            creados += 1
                        res_json.append({'error': False,
                                         'message': '%s documento(s) agregado(s). Recuerde reconstruir el RAG.' % creados})
                    else:
                        form = DocumentoRagAseguradoraAMForm(request.POST, request=request)
                        if form.is_valid():
                            documento = form.save(commit=False)
                            documento.rag = rag
                            documento.save(request=request)
                            res_json.append({'error': False, 'message': 'Documento agregado. Recuerde reconstruir el RAG.'})
                        else:
                            raise FormError(form)
                elif action == 'add_qa':
                    # Pregunta y respuesta cargadas a mano. Se guardan como un documento
                    # de TEXTO con el MISMO formato que usa el aprendizaje por 👍
                    # (`_aprender_feedback`), asi el indice trata igual lo que aprende
                    # solo y lo que se le ensena a proposito — y no hace falta un tipo
                    # nuevo ni una migracion. Al reconstruir se indexa con tipo QA
                    # (motores/rag.py) y la fuente de verdad lo sirve sin LLM.
                    from ia.rag.vectorstore import texto_qa
                    rag =Modelo.objects.get(pk=int(request.POST['rag_id']), status=True)
                    pregunta = (request.POST.get('qa_pregunta') or '').strip()
                    respuesta = (request.POST.get('qa_respuesta') or '').strip()
                    if not pregunta or not respuesta:
                        raise ValueError('Escribí la pregunta y su respuesta.')
                    documento = DocumentoRagAseguradora(
                        rag=rag,
                        tipo=DocumentoRagAseguradora.TIPO_TEXTO,
                        texto=texto_qa(pregunta, respuesta),
                        descripcion=(request.POST.get('qa_descripcion') or '').strip()
                                    or 'P/R: %s' % pregunta[:60])
                    documento.save(request=request)
                    log('Agregó una pregunta/respuesta al RAG %s' % rag, request, 'add')
                    res_json.append({'error': False,
                                     'message': 'Pregunta y respuesta agregadas. '
                                                'Reconstruí el RAG para que entren al índice.'})
                elif action == 'delete_documento':
                    documento = DocumentoRagAseguradora.objects.get(pk=int(request.POST['id']), status=True)
                    documento.status = False
                    documento.save()
                    res_json.append({'error': False, 'message': 'Documento eliminado. Recuerde reconstruir el RAG.'})
        except ValueError as ex:
            res_json.append({'error': True, 'message': str(ex)})
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            res_json.append({'error': True, 'message': 'Intente Nuevamente: %s' % ex})
        return JsonResponse(res_json, safe=False)

    if 'action' in request.GET:
        data['action'] = action = request.GET['action']
        if action == 'check_tika':
            import requests as _requests
            from ia.red.urls import get_tika_url
            url = get_tika_url()
            if not url:
                return JsonResponse({'result': False,
                                     'mensaje': 'La URL de Tika no está configurada. Regístrela en '
                                                'Configuración del Sistema, tab "Configuración IA".'})
            try:
                resp = _requests.get(url + '/version', timeout=8)
                if resp.status_code == 200:
                    return JsonResponse({'result': True,
                                         'mensaje': 'Tika ACTIVO en %s — %s' % (url, (resp.text or '').strip()[:80])})
                return JsonResponse({'result': False, 'mensaje': 'Tika respondió HTTP %s en %s' % (resp.status_code, url)})
            except Exception as ex:
                return JsonResponse({'result': False, 'mensaje': 'Tika NO responde en %s: %s' % (url, ex)})
        if action == 'add':
            data['form'] = Formulario()
            template = get_template('ia/rag/form.html')
            return JsonResponse({'result': True, 'data': template.render(data)})
        if action == 'change':
            # Un pk inexistente daba 500 en vez de un aviso.
            try:
                data['id'] = pk = int(request.GET['id'])
                filtro = Modelo.objects.get(pk=pk, status=True)
            except (Modelo.DoesNotExist, ValueError, KeyError):
                return JsonResponse({'result': False, 'message': 'Registro no encontrado.'},
                                    status=404)
            data['filtro'] = filtro
            data['form'] = Formulario(initial=model_to_dict(filtro), instance=filtro)
            template = get_template('ia/rag/form.html')
            return JsonResponse({'result': True, 'data': template.render(data)})
        if action == 'ver_contenido':
            from ia.rag.vectorstore import cargar_chunks
            rag = Modelo.objects.get(pk=int(request.GET['id']), status=True)
            chunks = cargar_chunks(rag.vectorstore_path) if rag.vectorstore_path else []
            _TIPOS = {
                'plan_am': 'Plan (catálogo)', 'dental_am': 'Plan dental', 'regla_am': 'Regla del engine',
                'qa_feedback': 'Aprendida 👍',
            }
            fragmentos, tipos_conteo = [], {}
            for ch in chunks[:200]:
                meta = ch.get('m') or {}
                if meta.get('tipo') in _TIPOS:
                    tipo = _TIPOS[meta['tipo']]
                elif meta.get('documento_id'):
                    tipo = 'Documento/PDF'
                else:
                    tipo = 'Texto'
                tipos_conteo[tipo] = tipos_conteo.get(tipo, 0) + 1
                fragmentos.append({'tipo': tipo, 'texto': (ch.get('c') or '')[:1200]})
            template = get_template('ia/rag/contenido.html')
            return JsonResponse({'result': True, 'data': template.render({
                'rag': rag, 'fragmentos': fragmentos, 'total': len(chunks),
                'tipos': sorted(tipos_conteo.items()),
            })})
        if action == 'info_construir':
            rag = Modelo.objects.get(pk=int(request.GET['id']), status=True)
            info = {'rag': rag, 'documentos': list(rag.get_documentos())}
            if rag.aseguradora_id:
                from cotizador_am.models import PlanAM, ReglaRecomendacionAM
                info['num_planes'] = PlanAM.objects.filter(aseguradora=rag.aseguradora, status=True).count()
                info['num_reglas'] = (ReglaRecomendacionAM.objects.filter(
                    plan__aseguradora=rag.aseguradora, status=True).count() if rag.incluir_reglas else 0)
            else:
                info['num_planes'] = 0
                info['num_reglas'] = 0
            _, key_emb = rag.credenciales_embeddings()
            info['con_semantica'] = bool(key_emb)
            template = get_template('ia/rag/confirmar_construir.html')
            return JsonResponse({'result': True, 'data': template.render(info), 'id': rag.pk})
        if action == 'probar':
            rag = Modelo.objects.get(pk=int(request.GET['id']), status=True)
            from ia.models import CredencialIA
            template = get_template('ia/rag/probar.html')
            return JsonResponse({'result': True, 'data': template.render({
                'rag': rag, 'credencial': CredencialIA.administrativa(),
                'total_fragmentos': rag.total_fragmentos,
            })})
        if action == 'documentos':
            data['rag'] = rag = Modelo.objects.get(pk=int(request.GET['id']), status=True)
            data['documentos'] = rag.get_documentos()
            data['form'] = DocumentoRagAseguradoraAMForm()
            template = get_template('ia/rag/documentos.html')
            return JsonResponse({'result': True, 'data': template.render(data, request)})

    criterio, filtros, url_vars = request.GET.get('criterio', ''), Q(status=True), ''
    if criterio:
        filtros = filtros & Q(aseguradora__nombre__icontains=criterio)
        data['criterio'] = criterio
        url_vars += '&criterio=' + criterio
    listado = Modelo.objects.filter(filtros).select_related('aseguradora').order_by('es_general', 'aseguradora__nombre')
    data['list_count'] = listado.count()
    data['url_vars'] = url_vars
    data['tiene_general'] = Modelo.objects.filter(es_general=True, status=True).exists()
    paginador(request, listado, 20, data)
    return render(request, 'ia/rag/listado.html', data)
