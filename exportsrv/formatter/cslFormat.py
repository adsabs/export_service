# -*- coding: utf-8 -*-

from html import unescape

from flask import current_app
from citeproc import Citation, CitationItem
from citeproc import CitationStylesStyle, CitationStylesBibliography
from citeproc import formatter
from citeproc.source.json import CiteProcJSON
import re
import os

from exportsrv.formatter.format import Format
from exportsrv.formatter.ads import adsFormatter, adsOrganizer, adsJournalFormat, adsOutputFormat
from exportsrv.formatter.toLaTex import encode_laTex, encode_laTex_author, html_to_laTex, encode_latex_doi
from exportsrv.utils import mathml_to_plaintext

# This class accepts JSON and sends it to citeproc library to get reformated
# We are supporting, as of end of 2024, 11 complete cls (formatting all the fields) and 20 syles that
# only format authors, used for custom format
# citeproc provides the plain and html export format, and for export we also need
# latex that is implemented.

class CSLFormat(Format):

    TEXT_STYLES = {'aas': 'aastex', 'aas-psj': 'aastex', 'icarus-text': 'icarus'}
    REGEX_TOKENIZE_CITA = re.compile(r'^(.*)\(?(\d{4})\)?')
    REGEX_TOKENIZE_BIBLIO = re.compile(r'^(.*?)(\\?\s*\d+.*)')


    def __init__(self, for_cls, csl_style, export_format=adsFormatter.unicode, journal_format=adsJournalFormat.default):
        """

        :param for_cls: input data for this class
        :param csl_style: export journal style
        :param export_format: export format
        """
        self.for_cls = for_cls
        self.csl_style = csl_style
        self.export_format = export_format
        self.journal_format = journal_format
        self.citation_item = []
        self.bibcode_list = []

        self.__update_data()

        # Process the JSON data to generate a citaproc-py BibliographySource.
        bib_source = CiteProcJSON(self.for_cls)

        csl_style_fullpath = os.path.realpath(__file__ + "/../../cslstyles")

        style_file = 'aastex' if csl_style == 'aastex-psj' else self.TEXT_STYLES.get(csl_style, csl_style)
        bib_style = CitationStylesStyle(os.path.join(csl_style_fullpath, style_file), validate=False)
        self.bibliography = CitationStylesBibliography(bib_style, bib_source, formatter.html)

        # Processing citations in a document needs to be done in two passes as for some
        # CSL styles, a citation can depend on the order of citations in the
        # bibliography and thus on citations following the current one.
        # For this reason, we first need to register all citations with the
        # CitationStylesBibliography.

        for item in self.for_cls:
            citation = Citation([CitationItem(item['id'])])
            self.citation_item.append(citation)
            self.bibliography.register(citation)
            # this is actually a bibcode that was passed in, but we have to use
            # one of CSLs predefined ids
            self.bibcode_list.append(''.join(item.get('locator', '')))


    def __update_data(self):
        """
        Update the container-title if needed for the specific style
        also apply latex encoding if needed for both title and container-title

        :return:
        """
        if self.csl_style in self.TEXT_STYLES:
            for data in self.for_cls:
                if self.csl_style == 'aas' and data['type'] not in ['book', 'dataset', 'software']:
                    data.pop('title', None)
                elif data.get('title'):
                    title = mathml_to_plaintext(data['title'])
                    data['title'] = re.sub(r'</?(?:sub|sup|i|b)>', '', title, flags=re.I)
                if self.csl_style == 'icarus-text':
                    # Icarus renders the page field, while CSLJson stores article IDs in number.
                    data['page'] = data.get('page') or data.get('number', '')
                else:
                    data['container-title'] = self.get_pub_abbrev(data['bibstem']) or data['container-title']
            return

        # for mnras we need abbreviation of the journal names
        # available from adsutils
        if (self.csl_style == 'mnras'):
            for data in self.for_cls:
                data['container-title-short'] = encode_laTex(Format(None).get_pub_abbrev(data['bibstem']))
                if data.get('DOI', None) is not None:
                    data['DOI'] = encode_latex_doi(data['DOI'])
        elif (self.csl_style == 'aastex') or (self.csl_style == 'aastex-psj') or (self.csl_style == 'aasj') or (self.csl_style == 'aspc'):
            # use macro (default)
            if self.journal_format == adsJournalFormat.macro or self.journal_format == adsJournalFormat.default:
                journal_macros = dict([(k, v) for k, v in current_app.config['EXPORT_SERVICE_AASTEX_JOURNAL_MACRO']])
                for data in self.for_cls:
                    if self.csl_style == 'aastex' and data['type'] not in ['book', 'dataset', 'software']:
                        # regular aastex does not include the title
                        tmp = data.pop('title')
                    data['container-title'] = journal_macros.get(Format(None).get_bibstem(data['bibstem']), encode_laTex(data['container-title']))
                    if data.get('title') is not None:
                        data['title'] = encode_laTex(data['title'])
                    if data.get('DOI', None) is not None:
                        data['DOI'] = encode_latex_doi(data['DOI'])
            elif self.journal_format == adsJournalFormat.abbreviated:
                for data in self.for_cls:
                    if self.csl_style == 'aastex' and data['type'] not in ['book', 'dataset', 'software']:
                        # regular aastex does not include the title
                        tmp = data.pop('title')
                    data['container-title'] = encode_laTex(Format(None).get_pub_abbrev(data['bibstem']))
                    if data.get('title') is not None:
                        data['title'] = encode_laTex(data['title'])
                    if data.get('DOI', None) is not None:
                        data['DOI'] = encode_latex_doi(data['DOI'])
            elif self.journal_format == adsJournalFormat.full:
                for data in self.for_cls:
                    if self.csl_style == 'aastex' and data['type'] not in ['book', 'dataset', 'software']:
                        # regular aastex does not include the title
                        tmp = data.pop('title')
                    data['container-title'] = encode_laTex(data['container-title'])
                    if data.get('title') is not None:
                        data['title'] = encode_laTex(data['title'])
                    if data.get('DOI', None) is not None:
                        data['DOI'] = encode_latex_doi(data['DOI'])
        # for SoPh we use journal abbreviation for some special journals only
        elif (self.csl_style == 'soph'):
            journal_abbrevation = current_app.config['EXPORT_SERVICE_SOPH_JOURNAL_ABBREVIATION']
            for data in self.for_cls:
                data['container-title'] = journal_abbrevation.get(Format(None).get_bibstem(data['bibstem']), encode_laTex(data['container-title']))
                if data.get('DOI', None) is not None:
                    data['DOI'] = encode_latex_doi(data['DOI'])
        # run title and container-title through latex encoding
        elif (self.csl_style == 'icarus'):
            for data in self.for_cls:
                data['container-title'] = encode_laTex(data['container-title'])
                data['title'] = encode_laTex(data['title'])
                if len(data.get('DOI', '')) > 0:
                    data['DOI'] = encode_latex_doi(data['DOI'])
        # run title and container-title through latex encoding
        elif (self.csl_style == 'apsj'):
            for data in self.for_cls:
                data['container-title'] = encode_laTex(data['container-title'])
                data['title'] = encode_laTex(data['title'])
        # remove doi indicator for these styles
        elif self.csl_style in ['agu', 'gsa', 'ams']:
            for data in self.for_cls:
                if len(data.get('DOI', '')) > 0:
                    data['DOI'] = data['DOI'].lstrip('doi:')
        # make sure the author list has a final period (if there's a given name, it'll get a period when the name is
        # converted to initials - this counts as the final period; we need to account for the situation where a
        # period is not introduced at that point)
        if self.csl_style == 'agu':
            for data in self.for_cls:
                author = data.get('author')
                if author:
                    last = author[-1]
                    if "family" in last and "given" not in last:
                        if not last["family"].endswith("."):
                            last["family"] += "."
        # remove MathML markup
        elif (self.csl_style == 'ieee'):
            for data in self.for_cls:
                data['title'] = mathml_to_plaintext(data['title'])


    def __update_author_etal(self, author, the_rest, bibcode):
        """

        :param author:
        :param bibcode:
        :return:
        """
        # for icarus we need to add # authors beside the first author
        # in case more authors were available CSL would turn it into first author name et. al.
        # hence, from CSL we get something like Siltala, J. et al.\
        # but we need to turn it to Siltala, J., and 12 colleagues
        if self.csl_style in ('icarus', 'icarus-text'):
            if (' et al.' in author):
                for data in self.for_cls:
                    if (data['locator'] == bibcode):
                        author = author.replace('et al.', 'and {} colleagues'.format(len(data['author']) - 1))
                        the_rest = the_rest.lstrip('\\')
        elif (self.csl_style == 'soph'):
            if ('et al.' in author):
                author = author.replace('et al.', 'and, ...')
        return author, the_rest


    def __update_author_etal_add_emph(self, author):
        """

        :param author:
        :return:
        """
        # for Solar Physics we need to put et al. in \emph, which was not do able on the CLS
        # side, and hence we need to add it here
        # but note that it only applies if the output format is in latex format
        if (self.csl_style == 'soph'):
            if ('et al.' in author) and (self.export_format == adsFormatter.latex):
                return author.replace('et al.', '\\emph{et al.}')
        return author


    def __tokenize_cita(self, cita):
        """

        :param cita: citation
        :return:
        """
        # cita (citation) is author(s) followed by year inside a parentheses
        # first remove the parentheses and then split the author and year fields
        cita = self.REGEX_TOKENIZE_CITA.findall(cita[1:-1])
        cita_author, cita_year = cita[0]
        return cita_author.strip(' ').rstrip('('), cita_year.strip(' ')


    def __tokenize_biblio(self, biblio):
        """

        :param biblio: bibliography
        :return:
        """
        # split the author and rest of biblio
        biblio = self.REGEX_TOKENIZE_BIBLIO.findall(biblio)
        biblio_author, biblio_rest = biblio[0]
        return biblio_author, biblio_rest


    def __format_output(self, cita, biblio, bibcode, index):
        """

        :param cita:
        :param biblio:
        :param bibcode:
        :param index:
        :return:
        """
        if self.csl_style in ('aas', 'aas-psj', 'aastex', 'aastex-psj'):
            # The CSL year suffix leaves a dangling comma when the publication group is empty.
            biblio = re.sub(r'(?<=\d{4}),\s*\.(?=\s*(?:doi:|$))', '.', biblio)

        if self.csl_style in self.TEXT_STYLES and self.export_format == adsFormatter.unicode:
            biblio = unescape(biblio)
        if self.csl_style == 'icarus-text':
            author, _, rest = biblio.partition('\\ ')
            author, rest = self.__update_author_etal(author, rest, bibcode)
            return (author + ' ' + rest.replace('\\ ', ' ')).strip()

        if self.csl_style in self.TEXT_STYLES:
            # The shared AASTeX layout inserts a TeX space after the authors.
            return biblio.replace('\\ ', ' ', 1).replace('. doi:', ', doi:', 1).rstrip()

        # these are text formats and do not need citation specified specifically like the latex formats
        if self.csl_style in ['apsj', 'ieee', 'agu', 'gsa', 'ams']:
            cita_author, cita_year = '', ''
            biblio_author = cita if self.csl_style == 'apsj' else ''
            biblio_rest = biblio.replace(cita,'')
            # do not need this, but since we are sending the formats all the fields, empty the bibcode
            bibcode = ''
        else:
            cita_author, cita_year = self.__tokenize_cita(cita)
            biblio_author, biblio_rest = self.__tokenize_biblio(biblio)

        # encode author if latex format
        if (self.export_format == adsFormatter.latex):
            cita_author = encode_laTex_author(cita_author)
            biblio_author = encode_laTex_author(biblio_author)

            # some adjustments to the what is returned from CSL that we can not do with CSL
            cita_author = html_to_laTex(self.__update_author_etal_add_emph(cita_author))
            biblio_author, biblio_rest = self.__update_author_etal(biblio_author, biblio_rest, bibcode)
            biblio_author = html_to_laTex(biblio_author)
            biblio_rest = html_to_laTex(biblio_rest)
        else:
            biblio_author, biblio_rest = self.__update_author_etal(biblio_author, biblio_rest, bibcode)

        format_style = {
            'mnras': u'\\bibitem[\\protect\\citeauthoryear{{{}}}{{{}}}]{{{}}} {}{}',
            'icarus': u'\\bibitem[{}({})]{{{}}} {}{}',
            'soph': u'\\bibitem[{}({})]{{{}}}{}{}',
            'aastex': u'\\bibitem[{}({})]{{{}}} {}{}',
            'aastex-psj': u'\\bibitem[{}({})]{{{}}} {}{}',
            'aspc': u'\\bibitem[{}({})]{{{}}} {}{}',
            'aasj': u'\\bibitem[{}({})]{{{}}} {}{}',
            'apsj': u'{}{}{}{}{}',
            'ieee': u'{}{}{}{}{}',
            'agu': u'{}{}{}{}{}',
            'gsa': u'{}{}{}{}{}',
            'ams': u'{}{}{}{}{}',
        }
        return format_style[self.csl_style].format(cita_author, cita_year, bibcode, biblio_author, biblio_rest)


    def get(self, export_organizer, output_format):
        """

        :param export_organizer: output format, default is plain
        :return: for adsOrganizer.plain returns the result of formatted records in a dict
        """
        references = []
        if (export_organizer == adsOrganizer.plain):
            num_docs = 0
            if self.export_format in (adsFormatter.unicode, adsFormatter.html, adsFormatter.latex):
                num_docs = len(self.bibcode_list)
                for cita, item, bibcode, i in zip(self.citation_item, self.bibliography.bibliography(), self.bibcode_list, range(len(self.bibcode_list))):
                    references.append(self.__format_output(str(self.bibliography.cite(cita, '')), str(item), bibcode, i+1))
            return self.formatted_export(output_format, num_docs, references, self.bibcode_list, '\n')
        if (export_organizer == adsOrganizer.citation_bibliography):
            for cita, item, bibcode in zip(self.citation_item, self.bibliography.bibliography(), self.bibcode_list):
                references.append("%s\n%s\n%s\n"%(bibcode, str(self.bibliography.cite(cita, '')), str(item)))
            return ''.join(references)
        if (export_organizer == adsOrganizer.bibliography):
            for item in self.bibliography.bibliography():
                references.append(str(item).replace('&amp;', '&'))
            return references
        return []
