"""Import restaurants.json and dishes.json into MongoDB.

The script uses each record's original id as the MongoDB _id.
Running it again replaces those same documents, so it does not
create duplicates.

From the backend folder:

    .\\.venv\\Scripts\\python.exe scripts\\import_dataset.py
"""

import json
import sys
from pathlib import Path

from pymongo import ReplaceOne
from pymongo.errors import PyMongoError

# Allow `import app...` when this file is run as a script.
BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_database_name  # noqa: E402
from app.core.database import get_database, ping_database  # noqa: E402

DATA_DIR = BACKEND_DIR / "data"

RESTAURANT_INDEXES = ("city", "is_open", "cuisine")
DISH_INDEXES = (
    "restaurant_id",
    "veg_type",
    "jain_friendly",
    "price",
    "spice_level",
    "allergens",
)


def load_json_array(filename: str) -> list[dict]:
    """Read a JSON list from backend/data without changing its values."""
    path = DATA_DIR / filename
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, list):
        raise RuntimeError(f"{filename} must contain a JSON list.")
    return payload


def duplicate_ids(records: list[dict], filename: str) -> list:
    """Return id values that appear more than once. Do not drop any record."""
    seen: set = set()
    duplicates: list = []
    for index, record in enumerate(records):
        if "id" not in record:
            raise RuntimeError(f"{filename} record {index} is missing id.")
        record_id = record["id"]
        if record_id in seen and record_id not in duplicates:
            duplicates.append(record_id)
        seen.add(record_id)
    return duplicates


def documents_for_import(records: list[dict]) -> list[dict]:
    """Copy each record and set _id to the original id. Other fields stay as-is."""
    documents = []
    for record in records:
        document = dict(record)
        document["_id"] = document["id"]
        documents.append(document)
    return documents


def upsert_documents(collection, documents: list[dict]) -> None:
    """Insert new documents and replace documents that already have the same _id."""
    operations = [
        ReplaceOne({"_id": document["_id"]}, document, upsert=True)
        for document in documents
    ]
    if operations:
        collection.bulk_write(operations, ordered=False)


def ensure_indexes(collection, fields: tuple[str, ...]) -> None:
    """Create the requested single-field indexes. Existing indexes are left in place."""
    for field in fields:
        collection.create_index(field)


def stored_records_match(collection, records: list[dict]) -> int:
    """Count source records whose stored fields differ. _id is ignored."""
    stored = {document["_id"]: document for document in collection.find()}
    mismatches = 0
    for record in records:
        document = stored.get(record["id"])
        if document is None:
            mismatches += 1
            continue
        for key, value in record.items():
            if document.get(key) != value:
                mismatches += 1
                break
    return mismatches


def print_verification(database, restaurants: list[dict], dishes: list[dict]) -> None:
    """Print counts, the dish-to-restaurant link, and duplicate-id checks."""
    restaurant_count = database.restaurants.count_documents({})
    dish_count = database.dishes.count_documents({})
    print(f"Restaurants imported: {restaurant_count}")
    print(f"Dishes imported: {dish_count}")

    grouped = list(
        database.dishes.aggregate(
            [
                {"$group": {"_id": "$restaurant_id", "dishes": {"$sum": 1}}},
                {"$sort": {"_id": 1}},
            ]
        )
    )
    counts = sorted({row["dishes"] for row in grouped})
    if len(grouped) == restaurant_count and counts == [25]:
        print(f"Dishes per restaurant: 25 for all {restaurant_count} restaurants")
    else:
        print(f"Dishes per restaurant: {len(grouped)} restaurants, counts {counts}")
        for row in grouped:
            if row["dishes"] != 25:
                print(f"  {row['_id']}: {row['dishes']} dishes")

    restaurant_ids = database.restaurants.distinct("_id")
    invalid_references = database.dishes.count_documents(
        {"restaurant_id": {"$nin": restaurant_ids}}
    )
    print(f"Invalid dish restaurant references: {invalid_references}")

    duplicate_restaurant_ids = restaurant_count - len(database.restaurants.distinct("_id"))
    duplicate_dish_ids = dish_count - len(database.dishes.distinct("_id"))
    print(f"Duplicate restaurant IDs: {duplicate_restaurant_ids}")
    print(f"Duplicate dish IDs: {duplicate_dish_ids}")

    restaurant_mismatches = stored_records_match(database.restaurants, restaurants)
    dish_mismatches = stored_records_match(database.dishes, dishes)
    print(f"Restaurant records differing from JSON: {restaurant_mismatches}")
    print(f"Dish records differing from JSON: {dish_mismatches}")


def main() -> int:
    """Load JSON, ping MongoDB, upsert both collections, then verify."""
    try:
        restaurants = load_json_array("restaurants.json")
        dishes = load_json_array("dishes.json")
    except (OSError, json.JSONDecodeError, RuntimeError) as error:
        print(f"Could not read the dataset: {error}")
        return 1

    repeated_restaurants = duplicate_ids(restaurants, "restaurants.json")
    repeated_dishes = duplicate_ids(dishes, "dishes.json")
    if repeated_restaurants or repeated_dishes:
        print("Import stopped because the JSON files contain duplicate ids.")
        print(f"Duplicate restaurant ids: {repeated_restaurants}")
        print(f"Duplicate dish ids: {repeated_dishes}")
        return 1

    try:
        ping_database()
        database = get_database()
    except (PyMongoError, RuntimeError, OSError) as error:
        print("MongoDB is not available. No records were imported.")
        print(f"Reason: {error}")
        print("Start MongoDB on 127.0.0.1:27017, then run this script again.")
        return 1

    print(f"Connected to database: {get_database_name()}")

    try:
        upsert_documents(database.restaurants, documents_for_import(restaurants))
        upsert_documents(database.dishes, documents_for_import(dishes))
        ensure_indexes(database.restaurants, RESTAURANT_INDEXES)
        ensure_indexes(database.dishes, DISH_INDEXES)
        print_verification(database, restaurants, dishes)
    except PyMongoError as error:
        print(f"Import failed after connecting to MongoDB: {error}")
        return 1

    print("Import finished.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
