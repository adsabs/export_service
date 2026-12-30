
# encoding=utf8
PYTHONIOENCODING="UTF-8"

from builtins import str

from flask import current_app, request
import requests
import re
from lxml import etree

from exportsrv.formatter.ads import adsFormatter
from exportsrv.identifiers import IdentifierError, bigquery_body, reconcile, search_query

re_valid_affiliation = re.compile(r'[A-Za-z]{3,}')


def _validate_export_response(data):
    if not isinstance(data, dict):
        raise IdentifierError('Invalid search response', 502)
    header = data.get('responseHeader')
    result = data.get('response')
    if not isinstance(header, dict) or header.get('status') != 0 or not isinstance(result, dict):
        raise IdentifierError('Invalid search response', 502)
    # A timed-out search can have consistent counts even when hits are missing.
    if str(header.get('partialResults', False)).lower() != 'false':
        raise IdentifierError('Search returned partial results', 502)
    count = result.get('numFound')
    docs = result.get('docs')
    if type(count) is not int or not isinstance(docs, list) or count != len(docs):
        raise IdentifierError('Search returned incomplete or inconsistent results', 502)
    for doc in docs:
        if not isinstance(doc, dict):
            raise IdentifierError('Invalid search document', 502)
        for field in ('bibcode', 'scix_id'):
            if doc.get(field) is not None and not isinstance(doc[field], str):
                raise IdentifierError('Invalid search identifier', 502)
        for field in ('alternate_bibcode', 'identifier'):
            aliases = doc.get(field)
            if aliases is None or isinstance(aliases, str):
                continue
            if not isinstance(aliases, list) or not all(isinstance(alias, str) for alias in aliases):
                raise IdentifierError('Invalid search aliases', 502)


def get_solr_data(bibcodes, fields, sort, start=0, encode_style=None, raise_on_error=False):
    """

    :param bibcodes:
    :param fields:
    :param raise_on_error: propagate Search request failures to the export views
    :param start:
    :param sort:
    :return:
    """
    authorization = current_app.config.get('SERVICE_TOKEN', None) or \
                    request.headers.get('X-Forwarded-Authorization', request.headers.get('Authorization', ''))

    identifiers = bibcodes  # Retain the legacy keyword for direct callers.
    rows = min(current_app.config['EXPORT_SERVICE_MAX_RECORDS_SOLR_BIGQUERY'], len(identifiers))

    try:
        if rows <= current_app.config['EXPORT_SERVICE_MAX_RECORDS_SOLR_QUERY']:
            params = {
                'q': search_query(identifiers),
                'rows': rows,
                'start': start,
                'sort': sort if sort != current_app.config['EXPORT_SERVICE_NO_SORT_SOLR'] else '',
                'fl': fields,
            }
            response = current_app.client.get(
                url=current_app.config['EXPORT_SOLR_QUERY_URL'],
                params=params,
                headers={'Authorization': authorization},
            )
        # otherwise go with bigquery
        else:
            params = {
                'q': '*:*',
                'wt': 'json',
                'rows': rows,
                'start': start,
                'sort': sort if sort != current_app.config['EXPORT_SERVICE_NO_SORT_SOLR'] else '',
                'fl': fields,
                'fq': '{!bitset}'
            }
            response = current_app.client.post(
                url=current_app.config['EXPORT_SOLR_BIGQUERY_URL'],
                params=params,
                data=bigquery_body(identifiers),
                headers={'Authorization': authorization, 'Content-Type': 'big-query/csv'}
            )

        response.raise_for_status()

        # make sure solr found the documents
        from_solr = response.json()
        _validate_export_response(from_solr)
        num_docs = from_solr['response'].get('numFound', 0)
        if num_docs > 0:
            for doc in from_solr['response']['docs']:
                # before proceeding remove the compounded field and assign it to individual count variables
                citations = doc.pop('[citations]', None)
                if citations is not None:
                    doc.update({u'num_references':citations['num_references']})
                    doc.update({u'num_citations':citations['num_citations']})
                # replace any html entities in both title and abstract
                for field in ['title', 'abstract']:
                    if field in doc:
                        field_str = doc.get(field)
                        if isinstance(field_str, list):
                            field_str[0] = replace_html_entity(field_str[0], encode_style)
                        elif isinstance(field_str, str):
                            field_str = replace_html_entity(field_str, encode_style)
                        doc[field] = field_str
                # if canonical affiliation is a valid affiliation, isn't just dashes use that, otherwise use aff
                aff_canonical = doc.pop('aff_canonical', None)
                if aff_canonical:
                    aff = [canonical if re_valid_affiliation.match(canonical) else regular for regular, canonical in zip(doc.get('aff'), aff_canonical)]
                    doc.update({u'aff': aff})
                # if there are multiple doi, most likely it is the published and arXiv dois, remove the arXiv
                if doc.get('doi') and len(doc.get('doi')) > 1:
                    doi = [d for d in doc['doi'] if 'arXiv' not in d]
                    doc['doi'] = doi
            result = from_solr['response']
            docs, missing = reconcile(result['docs'], identifiers,
                                      sort == current_app.config['EXPORT_SERVICE_NO_SORT_SOLR'],
                                      require_scix='scix_id' in fields.split(','))
            result.update(docs=docs, numFound=len(docs))
            if missing:
                result['unresolved'] = missing
            return from_solr
        current_app.logger.error('Solr returned {response}.'.format(response=response))
        return None
    except requests.exceptions.RequestException as e:
        # catastrophic error. bail.
        current_app.logger.error('Solr exception. Terminated request.')
        current_app.logger.error(str(e))
        if raise_on_error:
            raise IdentifierError('Search request failed', 502) from e
        return None

def get_eprint(solr_doc):
    """

    :param solr_doc:
    :return:
    """
    if 'eid' in solr_doc:
        eid = solr_doc.get('eid')
        if eid.startswith('arXiv') or eid.startswith('ascl'):
            return eid
    if 'identifier' in solr_doc:
        identifier = solr_doc.get('identifier')
        arxiv_category = ('astro-ph', 'cond-mat', 'gr-qc', 'hep-ex', 'hep-lat', 'hep-ph', 'hep-th', 'math-ph', 'nucl-ex',
                          'nucl-th', 'econ', 'eess', 'physics', 'quant-ph', 'math', 'nlin', 'cs', 'q-bio', 'q-fin', 'stat')
        for i in identifier:
            if ('arXiv:' in i) or ('ascl:' in i):
                return i
            if i.startswith(arxiv_category):
                return 'arXiv:' + i
    return ''

def replace_html_entity(text, encode_style):
    """

    :param text:
    :param encode_style:
    :return:
    """
    # note that some of these character apprently encoded in html, and some in latex
    if encode_style in [adsFormatter.default, adsFormatter.unicode]:
        html_entity_to_encode = {'&lt;': '<', '\\lt': '<',
                                 '&gt;': '>', '\\gt': '>',
                                 '&amp;': '&', '\\&': '&'}
    elif encode_style == adsFormatter.xml:
        html_entity_to_encode = {'&lt;': '&#60;', '\\lt': '&#60;',
                                 '&gt;': '&#62;', '\\gt': '&#62;',
                                 '&amp;': '&#38;', '\\&': '&#38;'}
    else:
        # make sure all the entities are in html (ie, replace all that are latex)
        html_entity_to_encode = {'\\lt': '&lt;',
                                 '\\gt': '&gt;',
                                 '\\&': '&amp;'}

    re_html_entity = re.compile(r'(%s)'%(r'|'.join([key.encode('unicode_escape').decode() for key in html_entity_to_encode.keys()])))

    for entity in re_html_entity.findall(text):
        # make sure text from solr was properly escaped
        entity = entity.encode('unicode_escape').decode()
        text = re.sub(entity, html_entity_to_encode.get(entity, ''), text)

    return text

def process_mathml(text, converter_func):
    """
    Generic processor: Replaces all MathML inline formulas
    using the provided converter_func.
    """
    REGEX_MATHML = re.compile(r"<inline-formula.*?</inline-formula>", re.DOTALL)
    def replace_mathml(match):
        chunk = match.group(0)

        cleaned = (
            chunk
            .replace("<inline-formula", "<div xmlns:mml=\"http://www.w3.org/1998/Math/MathML\"")
            .replace("</inline-formula>", "</div>")
            .replace("``", "\"")
            .replace("''", "\"")
        )

        parser = etree.XMLParser(recover=True)
        try:
            root = etree.fromstring(cleaned.encode(), parser=parser)
            if root is None:
                return ""
            math_el = root.xpath(".//*[local-name()='math']")
            if math_el:
                return converter_func(math_el[0])
        except Exception:
            return ""
        return ""

    return REGEX_MATHML.sub(replace_mathml, text)

def convert_to_plaintext(el):
    """
    Simply concatenates all text content inside the MathML element.
    """
    return "".join(el.itertext()).strip()

def convert_to_latex(el):
    """
    Recursively converts MathML elements into LaTeX.
    """
    if not isinstance(el, etree._Element):
        return ""

    # Safer tag handling
    if el.tag.startswith("{"):
        tag = el.tag.split("}", 1)[1]
    else:
        tag = el.tag

    if tag == "msup":
        base = convert_to_latex(el[0]).strip() or "{}"
        exp = convert_to_latex(el[1]).strip()
        return f"{base}$^{{{exp}}}$"

    if tag == "msub":
        base = convert_to_latex(el[0]).strip() or "{}"
        sub = convert_to_latex(el[1]).strip()
        return f"{base}$_{{{sub}}}$"

    if tag in ("mn", "mi", "mtext"):
        return "".join(el.itertext()).strip()

    if tag == "mrow":
        return "".join([convert_to_latex(child) for child in el])

    # Fallback
    return "".join(el.itertext()).strip()

def mathml_to_plaintext(text):
    return process_mathml(text, convert_to_plaintext)

def mathml_to_latex(text):
    return process_mathml(text, convert_to_latex)
