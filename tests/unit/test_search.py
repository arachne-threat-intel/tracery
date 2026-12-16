# -*- coding: utf-8 -*-

from itertools import product
from types import SimpleNamespace
from unittest.mock import Mock, patch

from searx.testing import SearxTestCase
from searx.search import SearchQuery, EngineRef
import searx.search
import searx.results


SAFESEARCH = 0
PAGENO = 1
PUBLIC_ENGINE_NAME = 'general dummy'
TEST_ENGINES = [
    {
        'name': PUBLIC_ENGINE_NAME,
        'engine': 'dummy',
        'categories': 'general',
        'shortcut': 'gd',
        'timeout': 3.0,
        'tokens': [],
    },
]


class SearchQueryTestCase(SearxTestCase):

    def test_repr(self):
        s = SearchQuery('test', [EngineRef('bing', 'general')], 'all', 0, 1, '1', 5.0, 'g')
        self.assertEqual(repr(s),
                         "SearchQuery('test', [EngineRef('bing', 'general')], 'all', 0, 1, '1', 5.0, 'g')")  # noqa

    def test_eq(self):
        s = SearchQuery('test', [EngineRef('bing', 'general')], 'all', 0, 1, None, None, None)
        t = SearchQuery('test', [EngineRef('google', 'general')], 'all', 0, 1, None, None, None)
        self.assertEqual(s, s)
        self.assertNotEqual(s, t)


class SearchTestCase(SearxTestCase):

    @classmethod
    def setUpClass(cls):
        searx.search.initialize(TEST_ENGINES)

    def setUp(self):
        self.setattr4test(searx.search, 'max_request_timeout', None)

    def test_timeout_simple(self):
        searx.search.max_request_timeout = None
        search_query = SearchQuery('test', [EngineRef(PUBLIC_ENGINE_NAME, 'general')],
                                   'en-US', SAFESEARCH, PAGENO, None, None)
        search = searx.search.Search(search_query)
        search.search()
        self.assertEqual(search.actual_timeout, 3.0)

    def test_timeout_query_above_default_nomax(self):
        searx.search.max_request_timeout = None
        search_query = SearchQuery('test', [EngineRef(PUBLIC_ENGINE_NAME, 'general')],
                                   'en-US', SAFESEARCH, PAGENO, None, 5.0)
        search = searx.search.Search(search_query)
        search.search()
        self.assertEqual(search.actual_timeout, 3.0)

    def test_timeout_query_below_default_nomax(self):
        searx.search.max_request_timeout = None
        search_query = SearchQuery('test', [EngineRef(PUBLIC_ENGINE_NAME, 'general')],
                                   'en-US', SAFESEARCH, PAGENO, None, 1.0)
        search = searx.search.Search(search_query)
        search.search()
        self.assertEqual(search.actual_timeout, 1.0)

    def test_timeout_query_below_max(self):
        searx.search.max_request_timeout = 10.0
        search_query = SearchQuery('test', [EngineRef(PUBLIC_ENGINE_NAME, 'general')],
                                   'en-US', SAFESEARCH, PAGENO, None, 5.0)
        search = searx.search.Search(search_query)
        search.search()
        self.assertEqual(search.actual_timeout, 3.0)

    def test_timeout_query_above_max(self):
        searx.search.max_request_timeout = 10.0
        search_query = SearchQuery('test', [EngineRef(PUBLIC_ENGINE_NAME, 'general')],
                                   'en-US', SAFESEARCH, PAGENO, None, 15.0)
        search = searx.search.Search(search_query)
        search.search()
        self.assertEqual(search.actual_timeout, 3.0)

    def test_external_bang(self):
        search_query = SearchQuery('yes yes',
                                   [EngineRef(PUBLIC_ENGINE_NAME, 'general')],
                                   'en-US', SAFESEARCH, PAGENO, None, None,
                                   external_bang="yt")
        search = searx.search.Search(search_query)
        results = search.search()
        # For checking if the user redirected with the youtube external bang
        self.assertTrue(results.redirect_url is not None)

        search_query = SearchQuery('youtube never gonna give you up',
                                   [EngineRef(PUBLIC_ENGINE_NAME, 'general')],
                                   'en-US', SAFESEARCH, PAGENO, None, None)

        search = searx.search.Search(search_query)
        results = search.search()
        # This should not redirect
        self.assertTrue(results.redirect_url is None)


class SearchDeadlineTestCase(SearxTestCase):

    def make_search(self, names, query_timeout=None):
        return searx.search.Search(SearchQuery(
            'test', [EngineRef(name, 'general') for name in names],
            timeout_limit=query_timeout))

    def make_processor(self, timeout, params=None):
        return SimpleNamespace(
            engine=SimpleNamespace(timeout=timeout, stats={'sent_search_count': 0}),
            get_params=Mock(return_value={} if params is None else params))

    def test_timeout_limits_only_shorten_engine_default(self):
        for maximum, query in product((None, 1.0, 3.0, 5.0), repeat=2):
            with self.subTest(maximum=maximum, query=query):
                processor = self.make_processor(3.0)
                with patch.dict(searx.search.processors, {'engine': processor}, clear=True), \
                        patch.object(searx.search, 'max_request_timeout', maximum):
                    requests, timeout = self.make_search(['engine'], query)._get_requests()
                self.assertEqual(timeout, min(value for value in (3.0, maximum, query)
                                              if value is not None))
                self.assertEqual(requests, [('engine', 'test', {})])
                self.assertEqual(processor.engine.stats['sent_search_count'], 1)

    def test_longest_runnable_engine_sets_default(self):
        fast = self.make_processor(1.0)
        slow = self.make_processor(3.0)
        skipped = self.make_processor(10.0)
        skipped.get_params.return_value = None
        with patch.dict(searx.search.processors,
                        {'fast': fast, 'slow': slow, 'skipped': skipped}, clear=True), \
                patch.object(searx.search, 'max_request_timeout', None):
            requests, timeout = self.make_search(['fast', 'slow', 'skipped'])._get_requests()
        self.assertEqual(timeout, 3.0)
        self.assertEqual([request[0] for request in requests], ['fast', 'slow'])
        self.assertEqual(skipped.engine.stats['sent_search_count'], 0)

    def test_empty_or_skipped_selection_has_no_deadline(self):
        skipped = self.make_processor(3.0)
        skipped.get_params.return_value = None
        for names, maximum, query in product(([], ['skipped']), (None, 5.0), (None, 5.0)):
            with self.subTest(names=names, maximum=maximum, query=query):
                with patch.dict(searx.search.processors, {'skipped': skipped}, clear=True), \
                        patch.object(searx.search, 'max_request_timeout', maximum):
                    search = self.make_search(names, query)
                    with patch.object(searx.search.Search, 'search_multiple_requests') as dispatch:
                        search.search_standard()
                    dispatch.assert_not_called()
                self.assertEqual(search.actual_timeout, 0)

    def test_partial_results_share_one_deadline(self):
        # A deterministic scheduler advances the clock only when joining workers.
        # The second slow worker must not receive a fresh timeout budget.
        clock = [100.25]
        workers = []
        joins = []

        class Worker:
            # search_multiple_requests() sets this from the engine name before
            # start(), the same way production sets it on the real thread
            _engine_name: str

            def __init__(self, target, args, name):
                self.target, self.args, self.name = target, args, name
                self.alive = True
                workers.append(self)

            def start(self):
                pass

            def join(self, timeout):
                joins.append((self._engine_name, timeout))
                if self._engine_name == 'fast':
                    self.target(*self.args)
                    self.alive = False
                else:
                    clock[0] += timeout

            def is_alive(self):
                return self.alive

        def finish(query, params, container, start_time, timeout):
            self.assertEqual((start_time, timeout), (100.0, 1.0))
            container.extend('fast', [{'answer': 'completed'}])

        processors = {'fast': SimpleNamespace(search=finish),
                      'slow': SimpleNamespace(search=Mock()),
                      'slower': SimpleNamespace(search=Mock())}
        search = self.make_search(list(processors))
        results = search.result_container
        search.start_time, search.actual_timeout = 100.0, 1.0
        engines = {name: SimpleNamespace(display_error_messages=True, paging=False,
                                         stats={'search_count': 0, 'result_count': 0})
                   for name in processors}
        with patch.dict(searx.search.processors, processors, clear=True), \
                patch.dict(searx.results.engines, engines, clear=True), \
                patch.object(searx.search.threading, 'Thread', Worker), \
                patch.object(searx.search.threading, 'enumerate', lambda: workers), \
                patch.object(searx.search, 'time', lambda: clock[0]):
            search.search_multiple_requests([(name, 'test', {}) for name in processors])
        self.assertEqual(joins, [('fast', 0.75), ('slow', 0.75), ('slower', 0.0)])
        self.assertEqual(set(results.answers), {'completed'})
        self.assertEqual({(name, kind) for name, kind, _ in results.unresponsive_engines},
                         {('slow', 'timeout'), ('slower', 'timeout')})
        self.assertEqual([worker._timeout for worker in workers], [False, True, True])
