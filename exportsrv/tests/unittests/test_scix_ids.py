from copy import deepcopy
from flask_testing import TestCase
from xml.etree import ElementTree as ET

import mock
from requests import RequestException

import exportsrv.app as app
from exportsrv.formatter.cslJson import CSLJson
from exportsrv.identifiers import SCIX_ID, search_query
from exportsrv.tests.unittests.stubdata import solrdata

FIRST = 'scix:ABCD-2345-EFGH'
SECOND = 'scix:6789-JKMN-PQRS'
CURRENT = '2018Wthr...73Q..35.'
OLD = '2018Wthr...73...35.'
UNKNOWN = 'scix:TVWX-YZ01-2345'


def record(scix_id=FIRST):
    doc = deepcopy(solrdata.data['response']['docs'][0])
    doc.update(scix_id=scix_id, identifier=[scix_id])
    doc.pop('bibcode', None)
    if scix_id == FIRST:
        doc.update(bibcode=CURRENT, alternate_bibcode=[OLD])
    return doc


def result(*docs):
    return {'responseHeader': {'status': 0}, 'response': {'numFound': len(docs), 'docs': list(docs)}}


class TestSciXIds(TestCase):

    def create_app(self):
        self.current_app = app.create_app(TESTING=True)
        return self.current_app

    def test_id_only_export(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            for name in [
                'bibtex', 'bibtexabs', 'ads', 'endnote', 'procite', 'ris', 'refworks', 'medlars',
                'dcxml', 'refxml', 'refabsxml', 'jatsxml', 'aastex', 'aastex-psj', 'icarus', 'mnras',
                'soph', 'aas', 'aas-psj', 'icarus-text', 'aspc', 'apsj', 'aasj', 'ieee', 'agu',
                'gsa', 'ams', 'custom', 'csl', 'votable', 'rss',
            ]:
                get.return_value.json.return_value = result(record(SECOND))
                payload = {'identifiers': [SECOND], 'outputformat': 2}
                if name == 'custom':
                    payload['format'] = '%R|%s|%u'
                if name == 'csl':
                    payload.update(style='aastex', format='1')
                response = self.client.post('/' + name, json=payload)
                assert response.status_code == 200
                assert response.json['num_docs'] == 1
                entry, = response.json['docs']
                assert entry['bibcode'] is None
                assert entry['scix_id'] == SECOND
                ref = entry['reference']
                assert ref and CURRENT not in ref
                if name in ('bibtex', 'bibtexabs', 'aastex', 'csl', 'custom', 'ads', 'rss', 'dcxml'):
                    assert SECOND in ref
                if name == 'custom':
                    assert ref.count(SECOND) == 2
                if name in ('refxml', 'refabsxml'):
                    assert ET.fromstring(ref).findtext('scix_id') == SECOND
                    assert '<bibcode>' not in ref
                if name == 'jatsxml':
                    assert ET.fromstring(ref).findtext(".//article-id[@pub-id-type='scix']") == SECOND
                if name == 'votable':
                    cells = ET.fromstring(ref).findall('TD')
                    assert cells[0].text is None and cells[-1].text == SECOND
                    assert 'ID="scix_id"' in response.json['header']

    def test_aliases_and_errors(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            get.return_value.json.side_effect = lambda: result(record())
            exports = []
            for value in (FIRST, FIRST.lower(), CURRENT, OLD):
                response = self.client.get('/bibtex/' + value)
                assert response.status_code == 200
                exports.append(response.data)
                if value in (CURRENT, OLD):
                    self.assertEqual(get.call_args[1]['params']['q'],
                                     f'bibcode:("{value}") OR alternate_bibcode:("{value}") OR identifier:("{value}")')
            assert len(set(exports)) == 1 and CURRENT.encode() in exports[0]
            assert self.client.post('/ads', data={'bibcode': OLD}).status_code == 200
            get.return_value.json.side_effect = lambda: result()
            assert self.client.post('/custom', json={'format': '%s', 'identifiers': [UNKNOWN]}).status_code == 404
            assert self.client.get('/ads/' + UNKNOWN).status_code == 404
            get.side_effect = RequestException()
            assert self.client.get('/ads/' + FIRST).status_code == 502

    def test_no_sort_and_partial_results(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            for missing in [None, '']:
                doc = record(SECOND)
                doc['bibcode'] = missing
                get.return_value.json.return_value = result(record(), doc, record())
                response = self.client.post('/bibtex', json={
                    'bibcode': [SECOND.lower(), OLD, FIRST.lower(), CURRENT, UNKNOWN],
                    'sort': 'no sort', 'outputformat': 2,
                })
                assert response.status_code == 200
                data = response.json
                assert data['unresolved'] == [UNKNOWN]
                assert data['num_docs'] == 2
                assert [(d['scix_id'], d['bibcode']) for d in data['docs']] == [(SECOND, None), (FIRST, CURRENT)]
                assert SECOND in data['docs'][0]['reference']
                params = get.call_args[1]['params']
                assert 'scix_id:' in params['q'] and 'alternate_bibcode:' in params['q']
                assert params['sort'] == ''

    def test_bigquery(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            with mock.patch.object(self.current_app.client, 'post') as post:
                for values, header in [
                    ([FIRST] * 101, 'scix_id'), ([CURRENT] * 101, 'bibcode'),
                    ([OLD, FIRST] * 1000, 'identifier'),
                ]:
                    post.reset_mock()
                    post.return_value.json.return_value = result(record())
                    response = self.client.post('/ads', json={'identifiers': values, 'sort': 'year asc'})
                    assert response.status_code == 200
                    assert 'unresolved' not in response.json
                    self.assertEqual(get.call_count, 0)
                    self.assertEqual(post.call_count, 1)
                    args = post.call_args[1]
                    assert args['data'] == '\n'.join([header] + values)
                    assert args['params']['sort'] == 'year asc'

    def test_boundaries(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            with mock.patch.object(self.current_app.client, 'post') as post:
                get.return_value.json.return_value = result(record())
                assert self.client.post('/ads', json={'identifiers': [FIRST] * 100}).status_code == 200
                self.assertEqual(get.call_count, 1)
                for values in ([FIRST] * 2001, [None, FIRST], [FIRST, ''], ['a\nb'], 'abc', []):
                    assert self.client.post('/ads', json={'identifiers': values}).status_code == 400
                assert self.client.post('/ads', json={'identifiers': [FIRST], 'bibcode': [CURRENT]}).status_code == 400
                for char in 'iIlLoOuUé':
                    assert self.client.get('/ads/' + FIRST.replace('A', char)).status_code == 400
                for value in (FIRST[:-1], FIRST + 'X', FIRST.replace('-', '_')):
                    assert self.client.get('/ads/' + value).status_code == 400
                assert SCIX_ID.fullmatch(UNKNOWN.lower())
                self.assertEqual(get.call_count, 1)
                self.assertEqual(post.call_count, 0)

    def test_invalid_search_identity(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            doc = record()
            del doc['scix_id']
            get.return_value.json.return_value = result(doc)
            assert self.client.get('/ads/' + CURRENT).status_code == 502
            other = record(SECOND)
            other['alternate_bibcode'] = [OLD]
            get.return_value.json.return_value = result(record(), other)
            assert self.client.get('/ads/' + OLD).status_code == 502

    def test_csl_genre(self):
        doc = record(SECOND)
        doc['bibstem'] = ['Test', 'Test...42']
        assert CSLJson(result(doc)).get()[0]['genre'] == 'Test...42'
        doc['bibstem'] = ['Conf', 'Conf.book.']
        assert CSLJson(result(doc)).get()[0]['genre'] == 'Conf.book'
        doc['bibstem'] = ['Test']
        assert CSLJson(result(doc)).get()[0]['genre'] == 'Test'
        del doc['bibstem']
        assert 'genre' not in CSLJson(result(doc)).get()[0]

    def test_query_quoting(self):
        assert r'a\"b' in search_query(['a"b'])

    def test_mixed_classic_and_get(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            get.return_value.json.side_effect = lambda: result(record(SECOND), record())
            payload = {'identifiers': [CURRENT, SECOND], 'keyformat': '%s'}
            response = self.client.post('/bibtex', json=payload, headers={'Authorization': 'Bearer example'})
            assert response.status_code == 200
            export = response.json['export']
            assert export.index(SECOND) < export.index(FIRST)
            assert get.call_args[1]['headers']['Authorization'] == 'Bearer example'
            response = self.client.post('/votable', json=payload)
            table = ET.fromstring(response.json['export'])
            rows = table.findall('.//{*}TR')
            assert [row[-1].text for row in rows] == [SECOND, FIRST]
            assert len(rows[0]) == len(rows[1]) == len(table.findall('.//{*}FIELD'))
            get.return_value.json.side_effect = lambda: result(record(SECOND))
            response = self.client.get('/bibtex/' + SECOND)
            assert response.status_code == 200 and SECOND.encode() in response.data

    def test_reject_unrelated_or_incomplete_results(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            assert self.client.post('/ads', json={'identifiers': ['10.1000/example']}).status_code == 400
            get.return_value.json.return_value = result(record())
            assert self.client.get('/ads/' + SECOND).status_code == 502
            get.return_value.json.return_value['response']['numFound'] = 2
            assert self.client.get('/ads/' + FIRST).status_code == 502

    def test_partial_string_response(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            get.return_value.json.return_value = result(record())
            response = self.client.post('/ads', json={'identifiers': [FIRST, UNKNOWN], 'outputformat': 0})
            assert response.status_code == 200
            assert response.headers['X-Unresolved-Count'] == '1'
            assert CURRENT in response.json

    def test_bibcode_case_and_order(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            with mock.patch.object(self.current_app.client, 'post') as post:
                get.return_value.json.side_effect = lambda: result(record())
                for value in (CURRENT.lower(), OLD.upper()):
                    response = self.client.get('/ads/' + value)
                    assert response.status_code == 200
                    assert CURRENT.encode() in response.data

                post.return_value.json.return_value = result(record(SECOND), record())
                response = self.client.post('/ads', json={
                    'bibcode': [OLD.upper(), SECOND, CURRENT.lower()] * 34,
                    'sort': 'no sort', 'outputformat': 2,
                })
                assert response.status_code == 200
                assert 'unresolved' not in response.json
                assert [item['scix_id'] for item in response.json['docs']] == [FIRST, SECOND]
                assert response.json['docs'][0]['bibcode'] == CURRENT
                self.assertEqual(post.call_count, 1)

    def test_partial_search_is_not_an_identifier_miss(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            for size in [0, 1, 2]:
                for flag in [True, 'true', 'omitted']:
                    data = result(*[record(), record(SECOND)][:size])
                    data['responseHeader']['partialResults'] = flag
                    get.return_value.json.return_value = data
                    response = self.client.post('/ads', json={'identifiers': [FIRST, SECOND]})
                    assert response.status_code == 502
                    assert 'unresolved' not in response.json

    def test_bigquery_partial_results(self):
        with mock.patch.object(self.current_app.client, 'post') as post:
            data = result(record())
            post.return_value.json.return_value = data
            for flag, expected in [(True, 502), (False, 200)]:
                data['responseHeader']['partialResults'] = flag
                assert self.client.post('/ads', json={'identifiers': [FIRST] * 101}).status_code == expected

    def test_missing_search_fields(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            for field in ['responseHeader', 'status', 'numFound', 'docs']:
                data = result(record())
                if field == 'responseHeader':
                    del data[field]
                elif field == 'status':
                    del data['responseHeader'][field]
                else:
                    del data['response'][field]
                get.return_value.json.return_value = data
                assert self.client.get('/ads/' + FIRST).status_code == 502

    def test_search_undercount(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            data = result(record())
            data['response']['numFound'] = 0
            get.return_value.json.return_value = data
            assert self.client.get('/ads/' + FIRST).status_code == 502

    def test_invalid_search_documents(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            for doc in [None, [], dict(record(), bibcode=42), dict(record(), scix_id=[]),
                        dict(record(), identifier=[FIRST, 3]), dict(record(), alternate_bibcode=4)]:
                get.return_value.json.return_value = result(doc)
                response = self.client.get('/ads/' + FIRST)
                self.assertEqual(response.status_code, 502)
                assert 'error' in response.json

    def test_partial_classic_response(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            get.return_value.json.side_effect = lambda: result(record())
            for name in ['ads', 'bibtex', 'refxml', 'aastex', 'votable', 'rss', 'custom']:
                payload = {'identifiers': [FIRST, UNKNOWN]}
                if name == 'custom':
                    payload['format'] = '%s'
                response = self.client.post('/' + name, json=payload)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json['unresolved'], [UNKNOWN])
                payload['identifiers'] = [FIRST]
                response = self.client.post('/' + name, json=payload)
                self.assertEqual(response.status_code, 200)
                assert 'unresolved' not in response.json

    def test_mixed_form_identifiers(self):
        with mock.patch.object(self.current_app.client, 'get') as get:
            get.return_value.json.return_value = result(record(), record(SECOND))
            response = self.client.post('/ads', data={'identifiers': [OLD, SECOND]})
            self.assertEqual(response.status_code, 200)
            assert OLD in get.call_args[1]['params']['q']
            assert SECOND in get.call_args[1]['params']['q']
