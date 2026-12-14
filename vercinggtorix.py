# VERSION: 0.2
# AUTHORS: VercinGGtoriX contributors
# LICENSING INFORMATION: GPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""qBittorrent search plugin for the local VercinGGtoriX service (Lighthouse).

Lighthouse indexes NIP-35 torrent announcements (Nostr kind 2003) into a
local SQLite database and exposes them through a Torznab API. This plugin
queries that API; it never contacts a Nostr relay itself.

Configuration is read from ``vercinggtorix.json``, next to this file:

    {"url": "http://127.0.0.1:9999", "api_key": "<Lighthouse API key>"}

Only the Python standard library is used, as required by qBittorrent.
"""

import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlencode

from novaprinter import prettyPrinter

_CONFIG_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'vercinggtorix.json')
_DEFAULT_URL = 'http://127.0.0.1:9999'
_TORZNAB_NS = '{http://torznab.com/schemas/2015/feed}'
_PAGE_SIZE = 100    # maximum accepted by Lighthouse
_MAX_RESULTS = 1000  # upper bound on results returned for one search
_TIMEOUT = 15       # seconds


def _load_configuration() -> Dict[str, Any]:
    """Return the configuration, or an empty dict if it cannot be read."""
    try:
        with open(_CONFIG_PATH, encoding='utf-8') as config_file:
            data = json.load(config_file)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


_CONFIG = _load_configuration()


class vercinggtorix:  # pylint: disable=invalid-name  # name imposed by qBittorrent
    """Search engine class; its name must match the file name."""

    url = str(_CONFIG.get('url', _DEFAULT_URL)).rstrip('/')
    name = 'VercinGGtoriX (Nostr NIP-35)'
    # qBittorrent category -> Torznab category identifiers
    supported_categories = {
        'all': '',
        'anime': '5070',
        'books': '7000',
        'games': '1000,4050',
        'movies': '2000',
        'music': '3000',
        'software': '4000',
        'tv': '5000',
    }

    def search(self, what: str, cat: str = 'all') -> None:
        """Print every result matching `what`, as expected by qBittorrent."""
        api_key = str(_CONFIG.get('api_key', ''))
        if not api_key:
            self._print_error(f"missing or invalid configuration file '{_CONFIG_PATH}'")
            return

        params = {'t': 'search', 'limit': str(_PAGE_SIZE)}
        query = self._fts_query(unquote(what))
        if query:
            params['q'] = query
        categories = self.supported_categories.get(cat.lower(), '')
        if categories:
            params['cat'] = categories

        for offset in range(0, _MAX_RESULTS, _PAGE_SIZE):
            params['offset'] = str(offset)
            try:
                items = self._fetch(params, api_key)
            except (OSError, ValueError, xml.etree.ElementTree.ParseError) as error:
                self._print_error(str(error))
                return
            for item in items:
                self._print_item(item)
            if len(items) < _PAGE_SIZE:
                return

    @staticmethod
    def _fts_query(text: str) -> str:
        """Turn free text into a safe SQLite FTS5 query.

        Lighthouse passes the query as-is to FTS5, where characters such as
        '-', '.', ':' or '"' are operators and make the search fail. Each
        word is therefore sent as a quoted string; FTS5 ANDs them together.
        """
        words = re.findall(r'\w+', text)
        return ' '.join(f'"{word}"' for word in words)

    def _fetch(self, params: Dict[str, str], api_key: str) -> List[xml.etree.ElementTree.Element]:
        """Run one Torznab request and return its <item> elements."""
        request = urllib.request.Request(
            f"{self.url}/api/torznab?{urlencode(params)}",
            # the key travels in a header so that it stays out of request logs
            headers={'X-API-Key': api_key},
        )
        # Lighthouse is local: never go through a proxy to reach it
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=_TIMEOUT) as response:
            root = xml.etree.ElementTree.fromstring(response.read())

        if root.tag == 'error':
            raise ValueError(root.get('description', 'Torznab error'))
        channel = root.find('channel')
        return [] if channel is None else channel.findall('item')

    def _print_item(self, item: xml.etree.ElementTree.Element) -> None:
        """Print one Torznab <item> in qBittorrent's format."""
        attrs = {attr.get('name'): attr.get('value', '') for attr in item.findall(f'{_TORZNAB_NS}attr')}
        link = attrs.get('magneturl') or item.findtext('link', '')
        # only magnet links are expected; anything else is dropped
        if not link.startswith('magnet:?'):
            return

        prettyPrinter({
            'link': link.replace('|', '%7C'),
            # '|' is the field delimiter of qBittorrent versions before 5.3
            'name': item.findtext('title', '').replace('|', ' '),
            'size': self._to_int(item.findtext('size')),
            # Lighthouse does not track peers: it always reports 0, i.e. unknown
            'seeds': self._to_int(attrs.get('seeders')) or -1,
            'leech': self._to_int(attrs.get('leechers')) or -1,
            'engine_url': self.url,
            'desc_link': '',
            'pub_date': self._to_timestamp(item.findtext('pubDate')),
        })

    def _print_error(self, message: str) -> None:
        """Show an error as a result row, the only channel qBittorrent offers."""
        prettyPrinter({
            'link': self.url,
            'name': f'VercinGGtoriX: {message}'.replace('|', ' '),
            'size': -1,
            'seeds': -1,
            'leech': -1,
            'engine_url': self.url,
            'desc_link': '',
            'pub_date': -1,
        })

    @staticmethod
    def _to_int(value: Optional[str]) -> int:
        try:
            return int(value or -1)
        except ValueError:
            return -1

    @staticmethod
    def _to_timestamp(value: Optional[str]) -> int:
        try:
            return int(datetime.strptime(value or '', '%a, %d %b %Y %H:%M:%S %z').timestamp())
        except ValueError:
            return -1
