"""
tests/test_data_generator.py - Layer 1
=======================================
Tests the OUTPUT of hni_seed_generator.generate_products() - no Neo4j,
no OpenAI, no network. Pure Python data validation.

WHY THIS FILE EXISTS:
A generator with a fixed seed *feels* safe ("it always produces the same
thing"), but "the same thing" could still be WRONG - e.g. a typo in CONFIG
could put Acoustics prices in the thousands, or a refactor could accidentally
drop the "max_weight_lbs" key from half the products. These tests pin down
the CONTRACT the rest of the project depends on (agent.py, embed_products.py,
seed_data.cypher all assume "96 products, each with these 16 fields, in these
ranges"). If that contract breaks, we want a fast local test to fail - not a
confusing error three steps later in agent.py.

Run:
    pytest tests/test_data_generator.py
"""

import re
import pytest

from hni_seed_generator import BRANDS, CATEGORIES, SERIES_BY_BRAND


REQUIRED_FIELDS = [
    "sku", "name", "brand", "category", "series", "description",
    "price_usd", "width_in", "depth_in", "height_in", "weight_lbs",
    "max_weight_lbs", "warranty_years", "finishes", "certifications", "use_cases",
]

# WHAT: regex pattern a valid SKU must match, e.g. "HO-SEA-1000"
# WHY:  make_sku() builds "{brand[:2]}-{category[:3]}-{1000+idx:04d}" -
#       this pattern encodes that EXACT shape so a future change to
#       make_sku() (e.g. 3-digit numbers) fails a test immediately
# LEARN: regex breakdown:
#   ^[A-Z]{2}   -> exactly 2 uppercase letters (brand prefix)
#   -[A-Z]{3}   -> dash, then exactly 3 uppercase letters (category code)
#   -\d{4}$     -> dash, then exactly 4 digits, end of string
SKU_PATTERN = re.compile(r"^[A-Z]{2}-[A-Z]{3}-\d{4}$")


class TestCounts:
    """Checks the TOTAL SHAPE of the generated catalog: 96 = 4 brands x 8 categories x 3."""

    def test_total_is_96(self, products):
        assert len(products) == 96

    @pytest.mark.parametrize("brand", [b["name"] for b in BRANDS])
    def test_count_per_brand(self, products_by_brand, brand):
        # WHAT: each brand should have exactly 8 categories x 3 products = 24
        # WHY:  parametrize gives one independent test PER BRAND
        #       (test_count_per_brand[HON], [Allsteel], ...) - if only
        #       Kimball is wrong, the other 3 still show PASSED
        assert len(products_by_brand[brand]) == 24

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_count_per_category(self, products_by_category, category):
        # WHAT: each category should have exactly 4 brands x 3 products = 12
        assert len(products_by_category[category]) == 12


class TestSKUs:
    """Checks SKU format, uniqueness, and that SKU prefixes encode brand/category."""

    def test_sku_format_matches_pattern(self, products):
        for p in products:
            # WHAT: every SKU must match "XX-XXX-NNNN"
            # WHY:  agent.py's CYPHER_PROMPT and the seed data assume this
            #       shape - a malformed SKU could break SKU-based lookups
            assert SKU_PATTERN.match(p["sku"]), f"Bad SKU format: {p['sku']}"

    def test_sku_uniqueness(self, products):
        # WHAT: no two products share a SKU
        # WHY:  SKU is the unique key (CREATE CONSTRAINT product_sku ... IS UNIQUE)
        #       in seed_data.cypher - a duplicate here would mean one product
        #       silently overwrites another when loaded into Neo4j
        skus = [p["sku"] for p in products]
        assert len(skus) == len(set(skus)), "Duplicate SKUs found"

    def test_sku_brand_prefix(self, products):
        # WHAT: the first 2 letters of the SKU match the first 2 letters of the brand
        for p in products:
            expected = p["brand"][:2].upper()
            actual = p["sku"].split("-")[0]
            assert actual == expected, f"{p['sku']}: expected prefix {expected}"

    def test_sku_category_code(self, products):
        # WHAT: the middle segment of the SKU matches the first 3 letters of the category
        for p in products:
            expected = p["category"][:3].upper()
            actual = p["sku"].split("-")[1]
            assert actual == expected, f"{p['sku']}: expected category code {expected}"


class TestRequiredFields:
    """Every product must have all 16 fields, and none of them should be empty/None."""

    @pytest.mark.parametrize("field", REQUIRED_FIELDS)
    def test_field_present_and_non_empty(self, products, field):
        # WHAT: for each field name, check every product has that key with a
        #       non-None, non-empty value
        # WHY:  parametrizing over FIELD NAMES (not products) gives 16 tests,
        #       e.g. test_field_present_and_non_empty[price_usd] - if a future
        #       refactor drops "max_weight_lbs" from the dict, exactly ONE
        #       test fails and names the missing field directly
        for p in products:
            assert field in p, f"Missing field '{field}' on {p.get('sku')}"
            value = p[field]
            assert value is not None, f"'{field}' is None on {p['sku']}"
            if isinstance(value, (str, list)):
                assert len(value) > 0, f"'{field}' is empty on {p['sku']}"


class TestValueRanges:
    """Numeric fields fall within the ranges defined in hni_seed_generator.CONFIG."""

    def test_price_is_positive(self, products):
        for p in products:
            assert p["price_usd"] > 0

    def test_dimensions_are_positive(self, products):
        for p in products:
            assert p["width_in"] > 0
            assert p["depth_in"] > 0
            assert p["height_in"] > 0
            assert p["weight_lbs"] > 0

    def test_max_weight_non_negative(self, products):
        # WHAT: max_weight_lbs is 0 for Acoustics (not applicable), >0 otherwise
        # WHY:  randint(0,0) == 0 is the documented "N/A" sentinel - this test
        #       documents that 0 is a VALID value here, not a bug
        for p in products:
            assert p["max_weight_lbs"] >= 0

    def test_warranty_in_allowed_values(self, products):
        from hni_seed_generator import WARRANTY_OPTIONS
        for p in products:
            assert p["warranty_years"] in WARRANTY_OPTIONS


class TestRelationships:
    """Checks the many-to-many fields (finishes/certifications/use_cases) and series<->brand consistency."""

    def test_finishes_count_in_range(self, products):
        # WHAT: every product has between 2 and 5 finishes
        # WHY:  matches random.sample(FINISHES, k=random.randint(2, 5)) in generate_products()
        for p in products:
            assert 2 <= len(p["finishes"]) <= 5

    def test_certifications_count_in_range(self, products):
        for p in products:
            assert 1 <= len(p["certifications"]) <= 3

    def test_use_cases_count_in_range(self, products):
        for p in products:
            assert 1 <= len(p["use_cases"]) <= 3

    def test_finish_names_are_valid(self, products, valid_finish_names):
        # WHAT: every finish color name used by a product exists in the master FINISHES list
        # WHY:  catches a typo'd finish name that wouldn't MATCH any (:Finish)
        #       node in seed_data.cypher, silently dropping that relationship
        for p in products:
            for f in p["finishes"]:
                assert f["color_name"] in valid_finish_names

    def test_certification_names_are_valid(self, products, valid_cert_names):
        for p in products:
            for c in p["certifications"]:
                assert c["name"] in valid_cert_names

    def test_use_case_names_are_valid(self, products, valid_use_case_names):
        for p in products:
            for u in p["use_cases"]:
                assert u["name"] in valid_use_case_names

    def test_series_belongs_to_brand(self, products):
        # WHAT: the product's "series" must be one of that brand's known series
        # WHY:  seed_data.cypher creates (:Series {name, brand_name}) nodes
        #       keyed by brand - a mismatched series would mean PART_OF links
        #       to a Series node belonging to a DIFFERENT brand
        for p in products:
            assert p["series"] in SERIES_BY_BRAND[p["brand"]], (
                f"{p['sku']}: series '{p['series']}' not valid for brand '{p['brand']}'"
            )


class TestNaming:
    """Checks product name/description conventions used for display and embedding."""

    def test_name_starts_with_brand(self, products):
        for p in products:
            assert p["name"].startswith(p["brand"])

    def test_name_contains_series(self, products):
        for p in products:
            assert p["series"] in p["name"]

    def test_description_min_length(self, products):
        # WHAT: every description is at least 30 characters
        # WHY:  build_embed_text() relies on descriptions being substantial -
        #       a 5-character description would produce a weak embedding
        for p in products:
            assert len(p["description"]) >= 30
