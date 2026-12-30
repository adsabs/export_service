# -*- coding: utf-8 -*-

from flask import current_app, request, Blueprint, Response
from flask_discoverer import advertise

import json

from exportsrv.utils import get_solr_data
from exportsrv.identifiers import IdentifierError, validate_identifiers
from exportsrv.formatter.ads import adsFormatter, adsCSLStyle, adsJournalFormat, adsOrganizer, adsOutputFormat
from exportsrv.formatter.cslJson import CSLJson
from exportsrv.formatter.cslFormat import CSLFormat
from exportsrv.formatter.xmlFormat import XMLFormat
from exportsrv.formatter.bibTexFormat import BibTexFormat
from exportsrv.formatter.fieldedFormat import FieldedFormat
from exportsrv.formatter.customFormat import CustomFormat
from exportsrv.formatter.voTableFormat import VOTableFormat
from exportsrv.formatter.rssFormat import RSSFormat
from exportsrv.tests.unittests.stubdata import solrdata

bp = Blueprint('export_service', __name__)

endpoint_registry = {} # name -> { type, handlers, routes, extensions }
def register_endpoint(name: str, type_: str, extension: str):
    types = ['tagged', 'LaTeX', 'XML', 'HTML', 'custom']
    extensions = ['txt', 'rtf', 'bib', 'xml', 'enw', 'rss']
    def decorator(func):
        if type_ not in types:
            raise ValueError(f"Type {type_} for format {name} is not an allowed value.")
        if extension not in extensions:
            raise ValueError(f"Extension {extension} for format {name} is not an allowed value.")
        entry = endpoint_registry.setdefault(name, {"type": type_, "handlers": [], "routes": [], "extension": extension})
        if func not in entry["handlers"]:
            entry["handlers"].append(func)
        return func
    return decorator

def default_solr_fields(author_limit=0):
    """

    :param author_limit:
    :return: list of fields needed from solr
    """
    fields = 'author,title,year,pubdate,pub,pub_raw,issue,volume,page,page_range,aff,aff_canonical,doi,abstract,' \
             'read_count,scix_id,bibcode,alternate_bibcode,identifier,copyright,keyword,doctype,[citations],comment,pubnote,version,' \
             'property,esources,data,isbn,eid,issn,arxiv_class,editor,series,publisher,bibstem,page_count,orcid_pub'
    if author_limit:
        fields += f',[fields author={author_limit} aff={author_limit} aff_canonical={author_limit}]'
    return fields


def return_response(results, status, request_type='', solr_data=None):
    """

    :param solr_data: Search response containing any unresolved identifiers
    :param results: results in a dict
    :param status: status code
    :return:
    """

    if status != 200:
        current_app.logger.error('sending response status={status}'.format(status=status))
        current_app.logger.error('sending response text={response}'.format(response=results))
        r = Response(response=json.dumps(results), status=status)
        r.headers['content-type'] = 'application/json'
        return r

    if request_type == 'POST':
        unresolved = solr_data['response'].get('unresolved') if solr_data else None
        if unresolved and isinstance(results, dict):
            results = dict(results, unresolved=unresolved)
        current_app.logger.info('sending response status={status}'.format(status=status))
        r = Response(response=json.dumps(results), status=status)
        r.headers['content-type'] = 'application/json'
        if unresolved and isinstance(results, str):
            r.headers['X-Unresolved-Count'] = str(len(unresolved))
        return r

    if request_type == 'GET':
        current_app.logger.info('sending response status={status}'.format(status=status))
        r = Response(response=results, status=status)
        r.headers['content-type'] = 'text/plain'
        return r

    return None


def return_bibTex_format_export(solr_data, include_abs, keyformat, max_author, author_cutoff, journal_format, export_output_format, request_type='POST'):
    """

    :param solr_data:
    :param include_abs:
    :param keyformat:
    :param max_author:
    :param author_cutoff:
    :param journal_format:
    :param export_output_format:
    :param request_type:
    :return:
    """
    if (solr_data is not None):
        bibTex_export = BibTexFormat(solr_data, keyformat=keyformat)
        return return_response(bibTex_export.get(include_abs=include_abs, max_author=max_author, author_cutoff=author_cutoff,
                                                 journal_format=journal_format, output_format=export_output_format),
                               200, request_type, solr_data)
    return return_response({'error': 'no result from solr'}, 404)


def return_fielded_format_export(solr_data, fielded_style, export_output_format, request_type='POST'):
    """

    :param solr_data:
    :param fielded_style:
    :param export_output_format:
    :param request_type:
    :return:
    """
    if (solr_data is not None):
        fielded_export = FieldedFormat(solr_data)
        if fielded_style == 'ADS':
            return return_response(fielded_export.get_ads_fielded(export_output_format), 200, request_type, solr_data)
        if fielded_style == 'EndNote':
            return return_response(fielded_export.get_endnote_fielded(export_output_format), 200, request_type, solr_data)
        if fielded_style == 'ProCite':
            return return_response(fielded_export.get_procite_fielded(export_output_format), 200, request_type, solr_data)
        if fielded_style == 'Refman':
            return return_response(fielded_export.get_refman_fielded(export_output_format), 200, request_type, solr_data)
        if fielded_style == 'RefWorks':
            return return_response(fielded_export.get_refworks_fielded(export_output_format), 200, request_type, solr_data)
        if fielded_style == 'MEDLARS':
            return return_response(fielded_export.get_medlars_fielded(export_output_format), 200, request_type, solr_data)

    return return_response({'error': 'no result from solr'}, 404)


def return_xml_format_export(solr_data, xml_style, export_output_format, request_type='POST'):
    """

    :param solr_data:
    :param xml_style:
    :param export_output_format:
    :param request_type:
    :return:
    """
    if (solr_data is not None):
        xml_export = XMLFormat(solr_data)
        if xml_style == 'DublinCore':
            return return_response(xml_export.get_dublincore_xml(output_format=export_output_format), 200, request_type, solr_data)
        if xml_style == 'Reference':
            return return_response(xml_export.get_reference_xml(include_abs=False, output_format=export_output_format), 200, request_type, solr_data)
        if xml_style == 'ReferenceAbs':
            return return_response(xml_export.get_reference_xml(include_abs=True, output_format=export_output_format), 200, request_type, solr_data)
        if xml_style == 'JATS':
            return return_response(xml_export.get_jats_xml(output_format=export_output_format), 200, request_type, solr_data)

    return return_response({'error': 'no result from solr'}, 404)


def return_csl_format_export(solr_data, csl_style, export_format, journal_format, export_output_format, request_type='POST'):
    """

    :param solr_data:
    :param csl_style:
    :param export_format:
    :param journal_format:
    :param export_output_format:
    :param request_type:
    :return:
    """
    if (solr_data is not None):
        csl_export = CSLFormat(CSLJson(solr_data).get(), csl_style, export_format, journal_format)
        return return_response(csl_export.get(export_organizer=adsOrganizer.plain, output_format=export_output_format), 200, request_type, solr_data)
    return return_response({'error': 'no result from solr'}, 404)


def return_votable_format_export(solr_data, export_output_format, request_type='POST'):
    """

    :param solr_data:
    :param export_output_format:
    :param request_type:
    :return:
    """
    if (solr_data is not None):
        votable_export = VOTableFormat(solr_data)
        return return_response(votable_export.get(export_output_format), 200, request_type, solr_data)
    return return_response({'error': 'no result from solr'}, 404)


def return_rss_format_export(solr_data, link, export_output_format, request_type='POST'):
    """

    :param solr_data:
    :param link:
    :param export_output_format:
    :param request_type:
    :return:
    """
    if (solr_data is not None):
        rss_export = RSSFormat(solr_data)
        return return_response(rss_export.get(link, export_output_format), 200, request_type, solr_data)
    return return_response({'error': 'no result from solr'}, 404)


def get_payload(request):
    """
    
    :param request: 
    :return: 
    """
    try:
        payload = request.get_json(force=True)  # post data in json
    except:
        payload = dict(request.form)
        for name in ('bibcode', 'identifiers'):
            if name in payload:
                payload[name] = request.form.getlist(name)

    if not payload:
        return {'error': 'no information received'}, 400
    if not isinstance(payload, dict):
        return {'error': 'Expected a JSON object'}, 400
    if 'identifiers' in payload and 'bibcode' in payload:
        return {'error': 'Supply either identifiers or bibcode'}, 400
    if 'bibcode' not in payload and 'identifiers' not in payload:
        return {'error': 'no bibcode found in payload (parameter name is `bibcode`)'}, 400
    
    return {'payload': payload}, 200

def get_a_payload_value(payload, key):
    """

    :param payload:
    :param key:
    :return:
    """
    if type(payload[key]) is list:
        return payload[key][0]
    return payload[key]


def get_export_journal_format_from_payload(payload):
    """
    local method to read journal format parameter
        1: Use AASTeX macros (default)
        2: Use Journal Abbreviations
        3: Use Full Journal Name
    :param payload:
    :return:
    """
    if 'journalformat' in payload:
        journal_format = get_a_payload_value(payload, 'journalformat')
        if not adsJournalFormat().verify(journal_format):
            journal_format = adsJournalFormat.default
    else:
        journal_format = adsJournalFormat.default
    return journal_format


def get_export_output_format_from_payload(payload):
    """
    local method to read export output format parameter
        1: Classic (default)
        2: Individual
    :param payload:
    :return:
    """
    if 'outputformat' in payload:
        output_format = get_a_payload_value(payload, 'outputformat')
        output_format = adsOutputFormat().verify(output_format)
    else:
        output_format = adsOutputFormat.classic
    return output_format


def export_post_payload_base(payload, style, format=-1):
    """

    :param payload:
    :param style:
    :param format:
    :return:
    """
    if 'sort' in payload:
        sort = get_a_payload_value(payload, 'sort')
    else:
        sort = 'date desc, bibcode desc'
    if 'authorlimit' in payload:
        author_limit = get_a_payload_value(payload, 'authorlimit')
    else:
        author_limit = 200

    identifiers = payload.get('identifiers', payload.get('bibcode'))
    if not isinstance(identifiers, list) or not any(identifiers):
        return {'error': 'at least one bibcode is needed in the list' if 'bibcode' in payload
                else 'at least one identifier is needed in the list'}, 400
    validate_identifiers(identifiers, current_app.config['EXPORT_SERVICE_MAX_RECORDS_SOLR_BIGQUERY'],
                         legacy='bibcode' in payload)
    current_app.logger.info('Exporting %d identifiers in %s with sort %s', len(identifiers), style, sort)
    if current_app.config['EXPORT_SERVICE_TEST_BIBCODE_GET'] == identifiers:
        return solrdata.data, 200

    results = get_solr_data(identifiers, default_solr_fields(author_limit), sort,
                            encode_style=adsFormatter().native_encoding(format), raise_on_error=True)
    if results is None:
        return {'error': 'no result from solr'}, 404
    return results, 200


@bp.errorhandler(IdentifierError)
def identifier_error(error):
    return return_response({'error': str(error)}, error.status)


def export_post_payload_BibTex(payload, style):
    """

    :param payload:
    :param style:
    :return:
    """

    if 'maxauthor' in payload:
        max_author = get_a_payload_value(payload, 'maxauthor')
        if max_author < 0:
            max_author = 0
    elif style == 'BibTex':
        max_author = 10
    else:
        # for BibTex Abs default is to display all authors and hence 0
        max_author = 0
    if 'keyformat' in payload:
        keyformat = get_a_payload_value(payload, 'keyformat')
    else:
        keyformat = '%R'
    if 'authorcutoff' in payload:
        author_cutoff = get_a_payload_value(payload, 'authorcutoff')
        if author_cutoff <= 0:
            author_cutoff = 200
    else:
        author_cutoff = 200
    journal_format = get_export_journal_format_from_payload(payload)
    return max_author, keyformat, author_cutoff, journal_format


def get_export_format_for_journal_style(payload, style):
    """

    :param payload:
    :param style:
    :return:
    """
    # for the following 3 there is a param to specify if journal should be turn into the macro
    if style in ['aastex', 'aspc', 'aasj']:
        if payload:
            return get_export_journal_format_from_payload(payload)

    # default for the following four is to keep the full journal name, and hence 3
    if style in ['icarus', 'mnras', 'soph', 'apsj']:
        return 3
    
    return -1


def export_get(bibcode, style, format=-1):
    """

    :param bibcode:
    :param style:
    :param format:
    :return:
    """
    if current_app.config['EXPORT_SERVICE_TEST_BIBCODE_GET'] == bibcode:
        return solrdata.data_2
    validate_identifiers([bibcode], 1, legacy=True)
    current_app.logger.debug('Exporting one identifier in %s', style)
    sort = 'date desc, bibcode desc'
    return get_solr_data(bibcodes=[bibcode], fields=default_solr_fields(), sort=sort,
                         encode_style=adsFormatter().native_encoding(format), raise_on_error=True)

@register_endpoint('BibTeX', 'tagged', 'bib')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/bibtex', methods=['POST'])
def bibTex_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'BibTex')
        if status == 200:
            max_author, keyformat, author_cutoff, journal_format = export_post_payload_BibTex(payload, 'BibTex')
            export_output_format = get_export_output_format_from_payload(payload)
            return return_bibTex_format_export(solr_data=results, include_abs=False,
                                               keyformat=keyformat, max_author=max_author, author_cutoff=author_cutoff,
                                               journal_format=journal_format, export_output_format=export_output_format)
    return return_response(results, status)

@register_endpoint('BibTeX', 'tagged', 'bib')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/bibtex/<bibcode>', methods=['GET'])
def bibTex_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_bibTex_format_export(solr_data=export_get(bibcode, 'BibTex'), include_abs=False,
                                       keyformat='%R', max_author=10, author_cutoff=200, journal_format=1,
                                       export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('BibTeX ABS', 'tagged', 'bib')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/bibtexabs', methods=['POST'])
def bibTex_abs_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'BibTex Abs')
        if status == 200:
            max_author, keyformat, author_cutoff, journal_format = export_post_payload_BibTex(payload, 'BibTex Abs')
            export_output_format = get_export_output_format_from_payload(payload)
            return return_bibTex_format_export(solr_data=results, include_abs=True,
                                               keyformat=keyformat, max_author=max_author, author_cutoff=author_cutoff,
                                               journal_format=journal_format, export_output_format=export_output_format)
    return return_response(results, status)

@register_endpoint('BibTeX ABS', 'tagged', 'bib')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/bibtexabs/<bibcode>', methods=['GET'])
def bibTex_abs_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_bibTex_format_export(solr_data=export_get(bibcode, 'BibTex Abs'), include_abs=True,
                                       keyformat='%R', max_author=0, author_cutoff=200, journal_format=1,
                                       export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('ADS', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/ads', methods=['POST'])
def fielded_ads_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'ADS')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_fielded_format_export(solr_data=results, fielded_style='ADS', export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('ADS', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/ads/<bibcode>', methods=['GET'])
def fielded_ads_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_fielded_format_export(solr_data=export_get(bibcode, 'ADS'), fielded_style='ADS', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('EndNote', 'tagged', 'enw')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/endnote', methods=['POST'])
def fielded_endnote_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'EndNote')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_fielded_format_export(solr_data=results, fielded_style='EndNote', export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('EndNote', 'tagged', 'enw')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/endnote/<bibcode>', methods=['GET'])
def fielded_endnote_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_fielded_format_export(solr_data=export_get(bibcode, 'EndNote'), fielded_style='EndNote', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('ProCite', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/procite', methods=['POST'])
def fielded_procite_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'ProCite')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_fielded_format_export(solr_data=results, fielded_style='ProCite', export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('ProCite', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/procite/<bibcode>', methods=['GET'])
def fielded_procite_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_fielded_format_export(solr_data=export_get(bibcode, 'ProCite'), fielded_style='ProCite', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('RIS', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/ris', methods=['POST'])
def fielded_refman_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'Refman')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_fielded_format_export(solr_data=results, fielded_style='Refman', export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('RIS', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/ris/<bibcode>', methods=['GET'])
def fielded_refman_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_fielded_format_export(solr_data=export_get(bibcode, 'Refman'), fielded_style='Refman', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('RefWorks', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/refworks', methods=['POST'])
def fielded_refworks_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'RefWorks')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_fielded_format_export(solr_data=results, fielded_style='RefWorks', export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('RefWorks', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/refworks/<bibcode>', methods=['GET'])
def fielded_refworks_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_fielded_format_export(solr_data=export_get(bibcode, 'RefWorks'), fielded_style='RefWorks', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('MEDLARS', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/medlars', methods=['POST'])
def fielded_medlars_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'MEDLARS')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_fielded_format_export(solr_data=results, fielded_style='MEDLARS', export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('MEDLARS', 'tagged', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/medlars/<bibcode>', methods=['GET'])
def fielded_medlars_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_fielded_format_export(solr_data=export_get(bibcode, 'MEDLARS'), fielded_style='MEDLARS', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('DC-XML', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/dcxml', methods=['POST'])
def xml_dublincore_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'DublinCore')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_xml_format_export(solr_data=results, xml_style='DublinCore', export_output_format=export_output_format)
    return return_response(results, status)

@register_endpoint('DC-XML', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/dcxml/<bibcode>', methods=['GET'])
def xml_dublincore_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_xml_format_export(solr_data=export_get(bibcode, 'DublinCore'), xml_style='DublinCore', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('REF-XML', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/refxml', methods=['POST'])
def xml_ref_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'Reference')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_xml_format_export(solr_data=results, xml_style='Reference', export_output_format=export_output_format)
    return return_response(results, status)

@register_endpoint('REF-XML', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/refxml/<bibcode>', methods=['GET'])
def xml_ref_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_xml_format_export(solr_data=export_get(bibcode, 'Reference'), xml_style='Reference', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('REFABS-XML', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/refabsxml', methods=['POST'])
def xml_refabs_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'ReferenceAbs')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_xml_format_export(solr_data=results, xml_style='ReferenceAbs', export_output_format=export_output_format)
    return return_response(results, status)

@register_endpoint('REFABS-XML', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/refabsxml/<bibcode>', methods=['GET'])
def xml_refabs_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_xml_format_export(solr_data=export_get(bibcode, 'ReferenceAbs'), xml_style='ReferenceAbs', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('JATS-XML', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/jatsxml', methods=['POST'])
def xml_jats_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'JATS')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_xml_format_export(solr_data=results, xml_style='JATS', export_output_format=export_output_format)
    return return_response(results, status)

@register_endpoint('JATS-XML', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/jatsxml/<bibcode>', methods=['GET'])
def xml_jats_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_xml_format_export(solr_data=export_get(bibcode, 'JATS'), xml_style='JATS', export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('AASTeX', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aastex', methods=['POST'])
def csl_aastex_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'aastex', 2)
        if status == 200:
            journal_format = get_export_journal_format_from_payload(payload)
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='aastex', export_format=adsFormatter.latex, journal_format=journal_format,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('AASTeX', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aastex/<bibcode>', methods=['GET'])
def csl_aastex_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'aastex', 2),
                                    csl_style='aastex', export_format=adsFormatter.latex, journal_format=adsJournalFormat.macro,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('AASTeX (PSJ)', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aastex-psj', methods=['POST'])
def csl_aastex_psj_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'aastex-psj', 2)
        if status == 200:
            journal_format = get_export_journal_format_from_payload(payload)
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='aastex-psj', export_format=adsFormatter.latex, journal_format=journal_format,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('AASTeX (PSJ)', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aastex-psj/<bibcode>', methods=['GET'])
def csl_aastex_psj_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'aastex-psj', 2),
                                    csl_style='aastex-psj', export_format=adsFormatter.latex, journal_format=adsJournalFormat.macro,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('Icarus', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/icarus', methods=['POST'])
def csl_icarus_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'icarus', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='icarus', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('Icarus', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/icarus/<bibcode>', methods=['GET'])
def csl_icarus_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'icarus', 2),
                                    csl_style='icarus', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('MNRAS', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/mnras', methods=['POST'])
def csl_mnras_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'mnras', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='mnras', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('MNRAS', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/mnras/<bibcode>', methods=['GET'])
def csl_mnras_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'mnras', 2),
                                    csl_style='mnras', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('Solar Physics', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/soph', methods=['POST'])
def csl_soph_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'soph', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='soph', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('Solar Physics', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/soph/<bibcode>', methods=['GET'])
def csl_soph_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'soph', 2),
                                    csl_style='soph', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('ASP Conference', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aspc', methods=['POST'])
def csl_aspc_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'aspc', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='aspc', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('ASP Conference', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aspc/<bibcode>', methods=['GET'])
def csl_aspc_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'aspc', 2),
                                    csl_style='aspc', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('AAS Journals', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aasj', methods=['POST'])
def csl_aasj_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'aasj', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='aasj', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('AAS Journals', 'LaTeX', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aasj/<bibcode>', methods=['GET'])
def csl_aasj_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'aasj', 2),
                                    csl_style='aasj', export_format=adsFormatter.latex, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('APS Journals', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/apsj', methods=['POST'])
def csl_apsj_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'apsj', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='apsj', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('APS Journals', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/apsj/<bibcode>', methods=['GET'])
def csl_apsj_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'apsj', 2),
                                    csl_style='apsj', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('IEEE', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/ieee', methods=['POST'])
def csl_ieee_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'ieee', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='ieee', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('IEEE', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/ieee/<bibcode>', methods=['GET'])
def csl_ieee_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'ieee', 2),
                                    csl_style='ieee', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('AAS', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aas', methods=['POST'])
def csl_aas_format_export_post():
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'aas', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='aas', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.abbreviated,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('AAS', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aas/<bibcode>', methods=['GET'])
def csl_aas_format_export_get(bibcode):
    return return_csl_format_export(solr_data=export_get(bibcode, 'aas', 2),
                                    csl_style='aas', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.abbreviated,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('AAS (PSJ)', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aas-psj', methods=['POST'])
def csl_aas_psj_format_export_post():
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'aas-psj', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='aas-psj', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.abbreviated,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('AAS (PSJ)', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/aas-psj/<bibcode>', methods=['GET'])
def csl_aas_psj_format_export_get(bibcode):
    return return_csl_format_export(solr_data=export_get(bibcode, 'aas-psj', 2),
                                    csl_style='aas-psj', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.abbreviated,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('Icarus (Text)', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/icarus-text', methods=['POST'])
def csl_icarus_text_format_export_post():
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'icarus-text', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='icarus-text', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('Icarus (Text)', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/icarus-text/<bibcode>', methods=['GET'])
def csl_icarus_text_format_export_get(bibcode):
    return return_csl_format_export(solr_data=export_get(bibcode, 'icarus-text', 2),
                                    csl_style='icarus-text', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('AGU', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/agu', methods=['POST'])
def csl_agu_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'agu', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='agu', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('AGU', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/agu/<bibcode>', methods=['GET'])
def csl_agu_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'agu', 2),
                                    csl_style='agu', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('GSA', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/gsa', methods=['POST'])
def csl_gsa_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'gsa', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='gsa', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('GSA', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/gsa/<bibcode>', methods=['GET'])
def csl_gsa_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'gsa', 2),
                                    csl_style='gsa', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('AMS (Meteorological)', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/ams', methods=['POST'])
def csl_ams_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'ams', 2)
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(solr_data=results,
                                            csl_style='ams', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                            export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('AMS (Meteorological)', 'HTML', 'rtf')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/ams/<bibcode>', methods=['GET'])
def csl_ams_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_csl_format_export(solr_data=export_get(bibcode, 'ams', 2),
                                    csl_style='ams', export_format=adsFormatter.unicode, journal_format=adsJournalFormat.full,
                                    export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('CSL', 'custom', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/csl', methods=['POST'])
def csl_format_export():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']

        if 'style' not in payload:
            return return_response({'error': 'no style found in payload (parameter name is `style`)'}, 400)
        if 'format' not in payload:
            return return_response({'error': 'no output format found in payload (parameter name is `format`)'}, 400)

        csl_style = payload['style']
        export_format = payload['format']

        if (not adsCSLStyle().verify(csl_style)):
            return return_response({'error': 'unrecognizable style (supprted formats are: ' + adsCSLStyle().get() + ')'}, 400)
        if (not adsFormatter().verify(export_format)):
            return return_response({'error': 'unrecognizable format (supprted formats are: unicode=1, html=2, latex=3)'}, 400)

        results, status = export_post_payload_base(payload, csl_style, export_format)
        if status == 200:
            export_journal_format = get_export_format_for_journal_style(payload, csl_style)
            export_output_format = get_export_output_format_from_payload(payload)
            return return_csl_format_export(results, csl_style, int(export_format), export_journal_format, export_output_format)

    return return_response(results, status)

@register_endpoint('custom', 'custom', 'txt')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/custom', methods=['POST'])
def custom_format_export():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']

        if 'format' not in payload:
            return return_response({'error': 'no custom format found in payload (parameter name is `format`)'}, 400)

        custom_format_str = get_a_payload_value(payload, 'format')

        if (len(custom_format_str) == 0):
            return return_response({'error': 'invalid custom format'}, 400)

        # pass the user defined format to CustomFormat to parse and we would be able to get which fields
        # in Solr we need to query on
        custom_export = CustomFormat(custom_format=custom_format_str)

        results, status = export_post_payload_base(payload, 'custom')
        if status == 200:
            custom_export.set_json_from_solr(results)
            export_output_format = get_export_output_format_from_payload(payload)
            return return_response(custom_export.get(output_format=export_output_format), 200, 'POST', results)

    return return_response(results, status)

@register_endpoint('VOTable', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/votable', methods=['POST'])
def votable_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'VOTable')
        if status == 200:
            export_output_format = get_export_output_format_from_payload(payload)
            return return_votable_format_export(solr_data=results, export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('VOTable', 'XML', 'xml')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/votable/<bibcode>', methods=['GET'])
def votable_format_export_get(bibcode):
    """

    :param bibcode:
    :return:
    """
    return return_votable_format_export(solr_data=export_get(bibcode, 'VOTable'), export_output_format=adsOutputFormat.default, request_type='GET')

@register_endpoint('RSS', 'XML', 'rss')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/rss', methods=['POST'])
def rss_format_export_post():
    """

    :return:
    """
    results, status = get_payload(request)
    if status == 200:
        payload = results['payload']
        results, status = export_post_payload_base(payload, 'RSS')
        if status == 200:
            if 'link' in payload:
                link = get_a_payload_value(payload, 'link')
            else:
                link = ''
            export_output_format = get_export_output_format_from_payload(payload)
            return return_rss_format_export(solr_data=results, link=link, export_output_format=export_output_format, request_type='POST')
    return return_response(results, status)

@register_endpoint('RSS', 'XML', 'rss')
@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/rss/<bibcode>/', defaults={'link': ''}, methods=['GET'])
@bp.route('/rss/<bibcode>/<path:link>', methods=['GET'])
def rss_format_export_get(bibcode, link):
    """

    :param bibcode:
    :param link:
    :return:
    """
    return return_rss_format_export(solr_data=export_get(bibcode, 'RSS'), link=link, export_output_format=adsOutputFormat.default, request_type='GET')

@advertise(scopes=[], rate_limit=[1000, 3600 * 24])
@bp.route('/manifest', methods=['GET'])
def export_manifest_get():
    """
    Returns dict of available export formats with their format type
    """
    results = []
    for name, info in endpoint_registry.items():
        routes = info.get("routes", [])
        route = routes[0] if routes else None
        results.append({
            "name": name,
            "type": info.get("type"),
            "route": route,
            "extension": info.get("extension")
        })

    # using POST here returns JSON
    return return_response(results, 200, request_type='POST')

