"""Record lookup and reconciliation for export requests."""
import csv
import io
import re

BIBCODE = re.compile(r'[0-9]{4}\S{15}')
SCIX_ID = re.compile(r'scix:[0-9A-HJKMNP-TV-Z]{4}(?:-[0-9A-HJKMNP-TV-Z]{4}){2}', re.ASCII | re.I)


class IdentifierError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def validate_identifiers(values, limit, legacy=False):
    if len(values) > limit:
        raise IdentifierError(f'At most {limit} identifiers are supported')
    for value in values:
        if not isinstance(value, str) or not value.strip() or not value.isprintable():
            raise IdentifierError('Expected a non-empty identifier string')
        if value.lower().startswith('scix:'):
            if not SCIX_ID.fullmatch(value):
                raise IdentifierError('Invalid SciX ID')
        elif not legacy and not BIBCODE.fullmatch(value):
            raise IdentifierError('Expected a SciX ID or bibcode')


def lookup_key(value):
    # Preserve the spelling returned by Search in exports.
    return value.lower() if SCIX_ID.fullmatch(value) or BIBCODE.fullmatch(value) else value


def _split_identifiers(values):
    scix, legacy = [], []
    for value in values:
        if SCIX_ID.fullmatch(value):
            scix.append(value)
        else:
            legacy.append(value)
    return scix, legacy


def search_query(values):
    def clause(field, terms):
        quoted = ['"' + term.replace('\\', '\\\\').replace('"', '\\"') + '"' for term in terms]
        return field + ':(' + ' OR '.join(quoted) + ')'

    scix, legacy = _split_identifiers(values)
    clauses = []
    if scix:
        clauses.append(clause('scix_id', scix))
    if legacy:
        # Preserve the identifiers accepted by the original small-query path.
        for field in ('bibcode', 'alternate_bibcode', 'identifier'):
            clauses.append(clause(field, legacy))
    return ' OR '.join(clauses)


def bigquery_body(values):
    scix, legacy = _split_identifiers(values)
    if scix and legacy:
        header = 'identifier'
    elif scix:
        header = 'scix_id'
    else:
        header = 'bibcode'
    body = io.StringIO()
    writer = csv.writer(body, lineterminator='\n')
    writer.writerow([header])
    writer.writerows([value] for value in values)
    return body.getvalue().rstrip('\n')


def reconcile(docs, values, input_order, require_scix=True):
    """Resolve requested aliases to unique records, preserving Search or input order."""
    requested = {value: lookup_key(value) for value in values}
    names = set(requested.values())
    records = {}
    matches = {}
    for index, doc in enumerate(docs):
        scix_id = doc.get('scix_id')
        if require_scix and (not isinstance(scix_id, str) or not SCIX_ID.fullmatch(scix_id)):
            raise IdentifierError('Search returned a missing or invalid SciX ID', 502)
        # Narrow legacy projections do not request identity. Keep those rows distinct.
        key = lookup_key(scix_id) if scix_id else index
        records.setdefault(key, doc)
        aliases = [scix_id, doc.get('bibcode')]
        for field in ('alternate_bibcode', 'identifier'):
            extra = doc.get(field) or []
            aliases.extend([extra] if isinstance(extra, str) else extra)
        for alias in filter(None, aliases):
            name = lookup_key(alias)
            if name in names and matches.setdefault(name, key) != key:
                raise IdentifierError('Ambiguous record identifier', 502)

    if require_scix and len(set(matches.values())) != len(records):
        raise IdentifierError('Search returned records without matching identifiers', 502)
    if input_order:
        keys = dict.fromkeys(matches[name] for name in requested.values() if name in matches)
        docs = [records[key] for key in keys]
    else:
        docs = list(records.values())
    return docs, [value for value in values if requested[value] not in matches]
