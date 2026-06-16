"""
HNI GBSC Product Knowledge Graph - Synthetic Data Generator
============================================================
Brands: HON, Allsteel, HNI, Kimball
Outputs:
  seed_data.cypher  -> Neo4j MERGE statements (load via Browser or cypher-shell)
  products.json     -> raw JSON for embeddings / inspection

Run:
    python hni_seed_generator.py
"""

import random
import json

# WHAT: fixes the starting point of Python's pseudo-random number generator
# WHY:  every run produces the SAME "random" products in the SAME order ->
#       our pytest suite can assert exact counts/values without flakiness
# LEARN: "reproducibility" = same input + same code = same output, every time
random.seed(42)

# WHAT: the 4 furniture brands in our catalog, with attributes that become
#       properties on (:Brand) nodes in Neo4j
# WHY:  defining this as data (not hardcoded strings scattered everywhere)
#       means adding a 5th brand later is a one-line change
# LEARN: this is the "entity list" step of data modelling - same as listing
#        the rows you'd INSERT into a BRANDS lookup table in SQL
BRANDS = [
    {"name": "HON",      "hq": "Muscatine, Iowa",   "segment": "commercial"},
    {"name": "Allsteel", "hq": "Muscatine, Iowa",   "segment": "commercial"},
    {"name": "HNI",      "hq": "Muscatine, Iowa",   "segment": "corporate"},
    {"name": "Kimball",  "hq": "Jasper, Indiana",   "segment": "design"},
]

# WHAT: the 8 product categories - becomes (:Category) nodes
# WHY:  every brand will produce products in every category (4 brands x 8
#       categories x 3 products = 96 total), so this list drives the outer loop
CATEGORIES = [
    "Seating", "Desks", "Tables",
    "Storage", "Workstations", "Casegoods",
    "Acoustics", "Collaboration",
]

# WHAT: each brand's product line/series names - becomes (:Series) nodes,
#       linked back to their brand via brand_name
# WHY:  a dict keyed by brand name lets us look up "which series belong to
#       HON?" in O(1) instead of filtering a flat list every time
# LEARN: dict-of-lists is a common pattern for "one-to-many" relationships
#        in plain Python, before those relationships become graph edges
SERIES_BY_BRAND = {
    "HON":      ["Ignition 2.0", "Nucleus", "Convergence", "Voi", "Mod", "Valido", "Wave"],
    "Allsteel": ["Relate", "Sum", "Stride", "Access", "Terrace", "Clarity"],
    "HNI":      ["Global One", "Ensemble", "Horizon", "Symmetry", "Apex"],
    "Kimball":  ["Narrate", "Marketplace", "Hennessy", "Arch", "Reflect"],
}

# WHAT: industry certifications - becomes (:Certification) nodes
# WHY:  each product gets 1-3 of these via random.sample(), modelling the
#       real-world fact that products carry multiple compliance certs
CERTIFICATIONS = [
    {"name": "BIFMA e3",         "standard": "BIFMA e3-2019",      "year": 2019},
    {"name": "GREENGUARD Gold",  "standard": "UL 2818",            "year": 2014},
    {"name": "FSC Certified",    "standard": "FSC-C012345",        "year": 2020},
    {"name": "Level 2",          "standard": "SCS Global Services","year": 2018},
    {"name": "ANSI/BIFMA X5.1", "standard": "ANSI X5.1-2017",     "year": 2017},
]

# WHAT: available colors/materials - becomes (:Finish) nodes
# WHY:  products are "AVAILABLE_IN" multiple finishes (2-5 each), so this is
#       a many-to-many relationship - same shape as a junction table in SQL
FINISHES = [
    {"color_name": "Charcoal",     "material": "Mesh",         "hex_code": "#36454F"},
    {"color_name": "Black",        "material": "Polyurethane", "hex_code": "#1A1A1A"},
    {"color_name": "Mahogany",     "material": "Laminate",     "hex_code": "#C04000"},
    {"color_name": "Mocha",        "material": "Laminate",     "hex_code": "#967117"},
    {"color_name": "Gray Fog",     "material": "Fabric",       "hex_code": "#A8A8A8"},
    {"color_name": "Putty",        "material": "Powder Coat",  "hex_code": "#D4C8A8"},
    {"color_name": "Harvest",      "material": "Laminate",     "hex_code": "#D4AA70"},
    {"color_name": "Platinum",     "material": "Powder Coat",  "hex_code": "#E5E4E2"},
    {"color_name": "Onyx Leather", "material": "Leather",      "hex_code": "#0F0F0F"},
    {"color_name": "Cobalt Blue",  "material": "Fabric",       "hex_code": "#0047AB"},
    {"color_name": "Espresso",     "material": "Laminate",     "hex_code": "#4B2E2B"},
    {"color_name": "Snow White",   "material": "Powder Coat",  "hex_code": "#F5F5F0"},
]

# WHAT: the spaces a product is suitable for - becomes (:UseCase) nodes
# WHY:  lets the agent answer "what's good for an open plan office?" by
#       traversing (Product)-[:SUITABLE_FOR]->(UseCase {name: "Open Plan Office"})
USE_CASES = [
    {"name": "Open Plan Office", "space_type": "collaborative"},
    {"name": "Private Office",   "space_type": "executive"},
    {"name": "Conference Room",  "space_type": "meeting"},
    {"name": "Home Office",      "space_type": "residential"},
    {"name": "Classroom",        "space_type": "educational"},
    {"name": "Healthcare",       "space_type": "clinical"},
    {"name": "Breakout Space",   "space_type": "informal"},
    {"name": "Reception",        "space_type": "front-of-house"},
]

# WHAT: for each category, a pool of (name suffix, description) pairs to
#       randomly pick from when naming a product
# WHY:  keeps product names realistic ("HON Mod Mesh Task Chair") instead of
#       generic placeholders like "Product 1", "Product 2"
# LEARN: dict-of-lists-of-tuples - a tuple groups two related-but-fixed
#        values (name suffix + its matching description) that should never
#        be separated
TEMPLATES = {
    "Seating": [
        ("Task Chair",        "Ergonomic task chair with adjustable lumbar support and multi-function arms"),
        ("High-Back Chair",   "High-back executive chair with premium foam padding and leather wrap"),
        ("Guest Chair",       "Stationary guest chair with upholstered seat and back panel"),
        ("Stacking Chair",    "Lightweight polypropylene stacking chair for multi-use environments"),
        ("Mesh Task Chair",   "Breathable mesh back task chair with synchro-tilt mechanism"),
        ("Lounge Side Chair", "Upholstered side chair for reception and lounge seating areas"),
    ],
    "Desks": [
        ("L-Shape Desk",         "Corner configuration L-shape desk with box-file pedestal"),
        ("Sit-Stand Desk",       "Electric height-adjustable desk with programmable memory presets"),
        ("Single Pedestal Desk", "Standard rectangular desk with one box-file drawer pedestal"),
        ("Double Pedestal Desk", "Rectangular executive desk with dual box-file pedestals"),
        ("Computer Desk",        "Compact desk designed for single-monitor workstation setup"),
        ("Writing Desk",         "Clean-line writing desk with no pedestal, ideal for hot-desking"),
    ],
    "Tables": [
        ("Rectangular Conference Table", "Fixed-base conference table with wire management grommets"),
        ("Boat-Shape Conference Table",  "Boat-shape top for improved sightlines across large meetings"),
        ("Training Table",               "Flip-top nesting training table for rapid room reconfiguration"),
        ("Occasional Table",             "Low occasional table for lounge and reception areas"),
        ("Collaborative Standing Table", "Height-adjustable collaborative table with locking casters"),
        ("Round Meeting Table",          "Round pedestal meeting table for small team collaboration"),
    ],
    "Storage": [
        ("2-Drawer Lateral File",  "Two-drawer lateral file cabinet for letter or legal hanging folders"),
        ("4-Drawer Vertical File", "Four-drawer vertical file cabinet with full-extension ball-bearing slides"),
        ("3-Shelf Bookcase",       "Open-shelf bookcase with two adjustable shelves and fixed base"),
        ("Mobile Pedestal",        "Under-desk mobile pedestal with box-box-file configuration"),
        ("Storage Cabinet",        "Hinged-door storage cabinet with one adjustable interior shelf"),
        ("Overhead Storage Unit",  "Overhead cabinet to mount above worksurface with task light"),
    ],
    "Workstations": [
        ("Panel Workstation 6x6",  "Panel-based 6x6 foot workstation with overhead storage and tack board"),
        ("Panel Workstation 6x8",  "Panel-based 6x8 foot workstation with filing pedestal and overhead"),
        ("Benching Station 30W",   "30-inch individual benching station for open-plan office floors"),
        ("Benching Station 48W",   "48-inch wide benching station with integrated cable management"),
        ("L-Shape Workstation",    "Panel-based L-shape workstation with full-height privacy panels"),
        ("Collaborative Bench",    "Back-to-back benching module designed for team collaboration"),
    ],
    "Casegoods": [
        ("Credenza",         "Storage credenza with combination box-drawer and hinged door storage"),
        ("Overhead Hutch",   "Overhead hutch with glass doors, interior shelf, and integrated light"),
        ("Wardrobe Cabinet", "Full-height wardrobe cabinet with coat rod, mirror, and interior shelf"),
        ("Bridge Return",    "Worksurface bridge connecting desk and credenza in executive suites"),
        ("Corner Worktop",   "Curved corner worksurface for seamless L-suite configurations"),
        ("Bookcase Tall",    "Floor-to-ceiling bookcase unit with adjustable shelving system"),
    ],
    "Acoustics": [
        ("Acoustic Panel 4x4",   "2-inch thick 4x4 foot wall-mount acoustic panel, Class A fire rating"),
        ("Privacy Screen 24H",   "24-inch high freestanding desktop privacy screen with fabric wrap"),
        ("Acoustic Divider 60H", "60-inch freestanding acoustic room divider on glide base"),
        ("Desktop Screen Kit",   "Fabric desktop screen kit for benching noise and visual privacy"),
        ("Ceiling Baffle",       "Suspended acoustic ceiling baffle for open-plan noise control"),
        ("Phone Booth Pod",      "Single-person acoustic privacy pod with ventilation and power"),
    ],
    "Collaboration": [
        ("Lounge Chair",        "Upholstered barrel lounge chair for breakout and informal spaces"),
        ("Modular Sofa 2-Seat", "Two-seat modular sofa with metal sled base and tight-back cushion"),
        ("Ottoman Square",      "Upholstered square ottoman with casters for flexible space use"),
        ("High Stool",          "Counter-height stool with footrest for standing-height collaboration"),
        ("Soft Seating Bench",  "Upholstered bench seating unit for open corridors and lobbies"),
        ("Cafe Table 36H",      "36-inch high cafe table for informal standing collaboration"),
    ],
}

# WHAT: per-category numeric ranges for price, dimensions, weight, max weight
# WHY:  a "Tables" entry can legitimately cost $9000 (large conference table)
#       while "Acoustics" tops out around $780 - one global range would be unrealistic
# LEARN: each value is a (low, high) tuple, fed straight into random.randint(*range)
CONFIG = {
    "Seating":       {"price": (220,  1800), "w": (24,30), "d": (24,30), "h": (37,52), "wt": (28,60),  "max_wt": (250,400)},
    "Desks":         {"price": (350,  3200), "w": (48,72), "d": (24,36), "h": (28,48), "wt": (80,220), "max_wt": (100,200)},
    "Tables":        {"price": (500,  9000), "w": (48,144),"d": (24,48), "h": (28,31), "wt": (60,320), "max_wt": (200,800)},
    "Storage":       {"price": (200,  1400), "w": (18,42), "d": (18,24), "h": (28,72), "wt": (40,200), "max_wt": (100,300)},
    "Workstations":  {"price": (800,  5500), "w": (48,96), "d": (24,60), "h": (38,65), "wt": (120,420),"max_wt": (100,200)},
    "Casegoods":     {"price": (600,  4000), "w": (36,72), "d": (18,24), "h": (28,72), "wt": (80,220), "max_wt": (80,200)},
    "Acoustics":     {"price": (90,   780),  "w": (24,72), "d": (2,6),   "h": (24,72), "wt": (5,35),   "max_wt": (0,0)},
    "Collaboration": {"price": (280,  3200), "w": (24,84), "d": (24,36), "h": (30,46), "wt": (30,160), "max_wt": (200,500)},
}

# WHAT: possible warranty lengths in years
# WHY:  random.choice() picks one per product - real catalogs offer a small
#       fixed set of warranty tiers, not arbitrary numbers
WARRANTY_OPTIONS = [1, 3, 5, 10, 12]


def make_sku(brand: str, category: str, idx: int) -> str:
    # WHAT: builds a SKU like "HO-SEA-1000" from brand + category + a running index
    # WHY:  guarantees uniqueness (idx is global across the whole generation run)
    #       while still being human-readable - first 2 letters of brand,
    #       first 3 letters of category, 4-digit number
    # LEARN: f-strings with format specs - {1000+idx:04d} pads with leading
    #        zeros to always show 4 digits (1000 -> "1000", 5 -> "1005")
    return f"{brand[:2].upper()}-{category[:3].upper()}-{1000 + idx:04d}"


def generate_products() -> list:
    # WHAT: builds the full list of 96 product dicts (4 brands x 8 categories x 3 products)
    # WHY:  nested loops mirror the structure of the catalog itself - every
    #       brand makes something in every category
    # LEARN: this is the "ETL extract+transform" step - turning small reference
    #        lists (BRANDS, CATEGORIES, TEMPLATES) into full records, the same
    #        way a SQL script might CROSS JOIN lookup tables then enrich rows
    products, idx = [], 0
    for brand in BRANDS:
        series_pool = SERIES_BY_BRAND[brand["name"]]
        for category in CATEGORIES:
            cfg = CONFIG[category]
            # WHAT: pick 3 distinct (suffix, description) templates for this brand+category
            # WHY:  random.sample(pool, k=3) picks WITHOUT replacement -> no
            #       duplicate product types within the same brand+category
            # LEARN: random.sample = "pick k unique items", random.choice =
            #        "pick 1 item, repeats allowed across calls"
            picks = random.sample(TEMPLATES[category], k=3)
            for suffix, desc in picks:
                lo, hi = cfg["price"]
                # WHAT: design-segment brands (Kimball) get a 35% price premium
                # WHY:  models real market positioning - "design" brands cost more
                price = int(random.randint(lo, hi) * (1.35 if brand["segment"] == "design" else 1.0))
                # WHAT: pick ONE series and reuse it for both "name" and "series"
                # WHY:  these two fields must describe the SAME fact - calling
                #       random.choice() twice (once per field) could pick two
                #       DIFFERENT series, making the name and series disagree
                # LEARN: "single source of truth" - compute a shared value once,
                #        store it in a variable, reuse the variable everywhere
                series_choice = random.choice(series_pool)
                products.append({
                    "sku":            make_sku(brand["name"], category, idx),
                    "name":           f"{brand['name']} {series_choice} {suffix}",
                    "brand":          brand["name"],
                    "category":       category,
                    "series":         series_choice,
                    "description":    desc,
                    "price_usd":      price,
                    "width_in":       random.randint(*cfg["w"]),
                    "depth_in":       random.randint(*cfg["d"]),
                    "height_in":      random.randint(*cfg["h"]),
                    "weight_lbs":     random.randint(*cfg["wt"]),
                    # WHAT: Acoustics has max_wt (0,0) -> randint(0,0) == 0,
                    #       meaning "not applicable" rather than a real limit
                    "max_weight_lbs": random.randint(*cfg["max_wt"]) if cfg["max_wt"][0] > 0 else 0,
                    "warranty_years": random.choice(WARRANTY_OPTIONS),
                    # WHAT: every product gets 2-5 finishes, 1-3 certs, 1-3 use cases
                    # WHY:  random.randint(2,5) varies the SAMPLE SIZE itself,
                    #       not just which items - more realistic than a fixed count
                    "finishes":       random.sample(FINISHES,       k=random.randint(2, 5)),
                    "certifications": random.sample(CERTIFICATIONS, k=random.randint(1, 3)),
                    "use_cases":      random.sample(USE_CASES,      k=random.randint(1, 3)),
                })
                idx += 1
    return products


def esc(s) -> str:
    # WHAT: escapes single quotes so values can be safely embedded in Cypher string literals
    # WHY:  a product name containing an apostrophe (e.g. "Children's Chair")
    #       would otherwise break out of the surrounding '...' and corrupt the query
    # LEARN: this is the same idea as SQL parameter binding preventing injection -
    #        here we do it manually since we're building a static .cypher text file,
    #        not running parameterized queries
    return str(s).replace("'", "\\'")


def build_cypher(products: list) -> str:
    # WHAT: generates the entire seed_data.cypher file as one big string
    # WHY:  we're producing a STATIC SCRIPT to paste into Neo4j Browser /
    #       cypher-shell, not calling the database directly from Python here
    # LEARN: string building (list of lines + "\n".join) vs an ORM - an ORM
    #        (like SQLAlchemy) would let you write graph.run(MERGE...) directly
    #        from Python objects; here we deliberately produce a portable text
    #        file so it can be loaded without Python at all
    L = [
        "// HNI GBSC Product Knowledge Graph - Seed Data",
        f"// {len(products)} products | HON, Allsteel, HNI, Kimball",
        "",
        # WHAT: constraints enforce uniqueness on a property, like a PRIMARY KEY
        # WHY:  "IF NOT EXISTS" makes this safe to re-run (idempotent)
        # LEARN: idempotent = running it 1 time or 10 times gives the same end state
        "CREATE CONSTRAINT product_sku  IF NOT EXISTS FOR (p:Product)       REQUIRE p.sku        IS UNIQUE;",
        "CREATE CONSTRAINT brand_name   IF NOT EXISTS FOR (b:Brand)         REQUIRE b.name       IS UNIQUE;",
        "CREATE CONSTRAINT cat_name     IF NOT EXISTS FOR (c:Category)      REQUIRE c.name       IS UNIQUE;",
        "CREATE CONSTRAINT cert_name    IF NOT EXISTS FOR (c:Certification) REQUIRE c.name       IS UNIQUE;",
        "CREATE CONSTRAINT finish_color IF NOT EXISTS FOR (f:Finish)        REQUIRE f.color_name IS UNIQUE;",
        "CREATE CONSTRAINT usecase_name IF NOT EXISTS FOR (u:UseCase)       REQUIRE u.name       IS UNIQUE;",
        "CREATE CONSTRAINT series_key   IF NOT EXISTS FOR (s:Series)        REQUIRE s.name       IS UNIQUE;",
        "",
    ]
    # WHAT: one MERGE per brand, setting its properties
    # WHY:  MERGE = "create if it doesn't exist, otherwise match the existing
    #       node" - re-running this script never creates duplicate brands
    # LEARN: MERGE is to Cypher what "INSERT ... ON CONFLICT DO UPDATE" (upsert)
    #        is to SQL - CREATE alone would fail or duplicate on a second run
    for b in BRANDS:
        L.append(f"MERGE (b:Brand {{name: '{esc(b['name'])}'}}) SET b.headquarters = '{esc(b['hq'])}', b.segment = '{esc(b['segment'])}';")
    L.append("")
    for c in CATEGORIES:
        L.append(f"MERGE (:Category {{name: '{esc(c)}'}});")
    L.append("")
    for bn, sl in SERIES_BY_BRAND.items():
        for s in sl:
            L.append(f"MERGE (:Series {{name: '{esc(s)}', brand_name: '{esc(bn)}'}});")
    L.append("")
    for cert in CERTIFICATIONS:
        L.append(f"MERGE (:Certification {{name: '{esc(cert['name'])}'}}) SET standard = '{esc(cert['standard'])}', year = {cert['year']};")
    L.append("")
    for f in FINISHES:
        L.append(f"MERGE (:Finish {{color_name: '{esc(f['color_name'])}'}}) SET material = '{esc(f['material'])}', hex_code = '{esc(f['hex_code'])}';")
    L.append("")
    for u in USE_CASES:
        L.append(f"MERGE (:UseCase {{name: '{esc(u['name'])}'}}) SET space_type = '{esc(u['space_type'])}';")
    L.append("")
    # WHAT: for every product, emit one MERGE for the node plus one MATCH+MERGE
    #       per relationship (brand, category, series, certs, finishes, use cases)
    # WHY:  Neo4j relationships are created by MATCHing both endpoint nodes
    #       (already created above) and MERGE-ing the edge between them
    # LEARN: this is the graph equivalent of populating a foreign-key column
    #        AFTER both rows already exist - the edge is a separate statement,
    #        not a column on the Product row
    for p in products:
        sku = esc(p["sku"])
        L += [
            f"// {p['name']}",
            f"MERGE (p:Product {{sku: '{sku}'}}) SET p.name='{esc(p['name'])}', p.description='{esc(p['description'])}', p.price_usd={p['price_usd']}, p.width_in={p['width_in']}, p.depth_in={p['depth_in']}, p.height_in={p['height_in']}, p.weight_lbs={p['weight_lbs']}, p.max_weight_lbs={p['max_weight_lbs']}, p.warranty_years={p['warranty_years']};",
            f"MATCH (b:Brand {{name:'{esc(p['brand'])}'}}),(p:Product {{sku:'{sku}'}}) MERGE (b)-[:MAKES]->(p);",
            f"MATCH (c:Category {{name:'{esc(p['category'])}'}}),(p:Product {{sku:'{sku}'}}) MERGE (p)-[:IN_CATEGORY]->(c);",
            f"MATCH (s:Series {{name:'{esc(p['series'])}'}}),(p:Product {{sku:'{sku}'}}) MERGE (p)-[:PART_OF]->(s);",
        ]
        # WHAT: loop over this product's certs/finishes/use_cases (each is a
        #       list of 1-5 items chosen earlier by random.sample)
        # WHY:  these are many-to-many relationships, so each one needs its
        #       own MERGE edge statement
        for cert in p["certifications"]:
            L.append(f"MATCH (c:Certification {{name:'{esc(cert['name'])}'}}),(p:Product {{sku:'{sku}'}}) MERGE (p)-[:CERTIFIED_BY]->(c);")
        for fin in p["finishes"]:
            L.append(f"MATCH (f:Finish {{color_name:'{esc(fin['color_name'])}'}}),(p:Product {{sku:'{sku}'}}) MERGE (p)-[:AVAILABLE_IN]->(f);")
        for uc in p["use_cases"]:
            L.append(f"MATCH (u:UseCase {{name:'{esc(uc['name'])}'}}),(p:Product {{sku:'{sku}'}}) MERGE (p)-[:SUITABLE_FOR]->(u);")
        L.append("")
    return "\n".join(L)


def main():
    # WHAT: orchestrates the whole script - generate, write Cypher, write JSON
    # WHY:  separating generate_products() (data) from build_cypher() (output
    #       format) means we can add a new output format later without
    #       touching the data generation logic
    products = generate_products()
    with open("seed_data.cypher", "w", encoding="utf-8") as f:
        f.write(build_cypher(products))

    # WHAT: products.json stores a "flattened" version - finishes/certs/use_cases
    #       become lists of names (strings) instead of full dicts
    # WHY:  products.json feeds embed_products.py (Phase 3), which just needs
    #       readable text, not the full nested objects
    flat = []
    for p in products:
        fp = dict(p)
        fp["finishes"]       = [f["color_name"] for f in p["finishes"]]
        fp["certifications"] = [c["name"]        for c in p["certifications"]]
        fp["use_cases"]      = [u["name"]         for u in p["use_cases"]]
        flat.append(fp)
    with open("products.json", "w", encoding="utf-8") as f:
        json.dump(flat, f, indent=2)

    print(f"Generated {len(products)} products -> seed_data.cypher + products.json")


if __name__ == "__main__":
    main()
