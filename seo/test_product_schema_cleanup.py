import json
import unittest
from product_schema_cleanup import rewrite, SCRIPT


class CleanupTests(unittest.TestCase):
    def test_removes_only_unsupported_product_and_reference(self):
        graph = {'@context': 'https://schema.org', '@graph': [
            {'@type': 'Product', '@id': '#product', 'name': 'LEGO', 'sku': '76483'},
            {'@type': 'WebPage', 'about': {'@id': '#product'}, 'name': 'Instructions'},
            {'@type': 'VideoObject', 'name': 'Build', 'embedUrl': 'https://youtube.com/embed/abc'},
            {'@type': 'BreadcrumbList', 'itemListElement': []},
        ]}
        page = '<h1>Instructions £89.99</h1><script type="application/ld+json">' + json.dumps(graph) + '</script><p>Buy LEGO</p>'
        result, count = rewrite(page)
        self.assertEqual(count, 1)
        data = json.loads(SCRIPT.search(result).group(2))
        self.assertEqual([n['@type'] for n in data['@graph']], ['WebPage', 'VideoObject', 'BreadcrumbList'])
        self.assertNotIn('about', data['@graph'][0])
        self.assertEqual(data['@graph'][1], graph['@graph'][2])
        self.assertTrue(result.startswith('<h1>Instructions £89.99</h1>'))
        self.assertTrue(result.endswith('<p>Buy LEGO</p>'))
        self.assertEqual(rewrite(result), (result, 0))

    def test_keeps_supported_products_byte_for_byte(self):
        for key in ('offers', 'review', 'aggregateRating'):
            page = '<script type="application/ld+json">' + json.dumps({'@type': 'Product', key: {'data': 'present'}}) + '</script>'
            self.assertEqual(rewrite(page), (page, 0))

    def test_standalone_and_array_products(self):
        page = "<script type='application/ld+json'>[{\"@type\":\"Product\"},{\"@type\":\"BreadcrumbList\"}]</script>"
        result, count = rewrite(page)
        self.assertEqual(count, 1)
        self.assertEqual(json.loads(SCRIPT.search(result).group(2)), [{'@type': 'BreadcrumbList'}])

    def test_invalid_json_fails_without_mutation(self):
        with self.assertRaises(json.JSONDecodeError):
            rewrite('<script type="application/ld+json">{broken</script>')


if __name__ == '__main__':
    unittest.main()
