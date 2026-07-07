# Milvus Metadata Filter Fix

## Problem Description

The optional filter by key and value in the Document Search tab was not returning results when filtering by metadata fields (e.g., filtering by `tema: "pix"`), even though documents with that metadata existed in the database.

## Root Causes Identified

### 1. **Incorrect Metadata Storage Format**
**Location:** [`app.py`](app.py:383) (line 383, now fixed)

**Issue:** The metadata was being stored as a JSON string using `json.dumps()`:
```python
metadata_list.append(json.dumps(metadata, ensure_ascii=False))
```

**Problem:** The Milvus field `metadata_json` is defined as `DataType.JSON`, which expects a dictionary/object, not a JSON string. This prevented proper JSON field filtering.

**Fix:** Store metadata as a dictionary object directly:
```python
metadata_list.append(metadata)
```

### 2. **Incorrect Filter Expression Syntax**
**Location:** [`app.py`](app.py:444) (line 444, now fixed)

**Issue:** The filter expression used `and` operator:
```python
filter_expr = ' and '.join(filter_parts)
```

**Problem:** Milvus requires the `&&` operator for logical AND operations in filter expressions, not the word `and`.

**Fix:** Use the correct operator:
```python
filter_expr = ' && '.join(filter_parts)
```

### 3. **Missing Value Escaping**
**Location:** [`app.py`](app.py:445) (line 445, now fixed)

**Issue:** No escaping of special characters in filter values.

**Problem:** If a value contains double quotes or other special characters, it could break the filter expression syntax.

**Fix:** Added proper escaping:
```python
escaped_value = value.replace('"', '\\"')
```

### 4. **No Support for Array Fields**
**Location:** [`app.py`](app.py:449) (line 449, now fixed)

**Issue:** Filter only worked for scalar values (strings), not for array fields like `publico: ["pf", "pj"]`.

**Problem:** When a metadata field contains an array, simple equality check (`==`) doesn't work. Need to check if the value is contained in the array.

**Fix:** Use combined filter expression that works for both scalar and array values:
```python
filter_part = f'(metadata_json["{key}"] == "{escaped_value}" || ARRAY_CONTAINS(metadata_json["{key}"], "{escaped_value}"))'
```

This expression checks:
- If the field is a scalar string and equals the value, OR
- If the field is an array and contains the value

## Document Structure

Documents in Milvus follow this structure:
```json
{
  "title": "001 - Pix - Conceito",
  "body": "## Conteúdo Principal:...",
  "questions": ["O Pix funciona todos os dias?", ...],
  "metadata": {
    "assunto": "Conceito e funcionamento do Pix",
    "tema": "pix",
    "subtema": "pix_conceito",
    "acao_intencao": "informar",
    "chunk_id": "001",
    ...
  }
}
```

## Filter Syntax

The corrected filter expression for Milvus JSON fields:

### For Scalar Values (strings):
```python
# Single filter
metadata_json["tema"] == "pix"

# Multiple filters
metadata_json["tema"] == "pix" && metadata_json["status"] == "vigente"
```

### For Array Values:
```python
# Check if array contains value
ARRAY_CONTAINS(metadata_json["publico"], "pf")

# Multiple filters with arrays
metadata_json["tema"] == "pix" && ARRAY_CONTAINS(metadata_json["publico"], "pf")
```

### Universal Filter (works for both):
```python
# Works for both scalar and array fields
(metadata_json["publico"] == "pf" || ARRAY_CONTAINS(metadata_json["publico"], "pf"))
```

The implementation uses the universal approach, so filtering works automatically whether the field contains a single value or an array.

## Testing the Fix

After applying these changes, you need to:

1. **Re-ingest your data** - The existing data was stored incorrectly as JSON strings, so you must re-ingest to store metadata as proper JSON objects.

2. **Test the filter** - Try filtering by:
   - Key: `tema`, Value: `pix`
   - Key: `status`, Value: `vigente`
   - Multiple filters simultaneously

## Changes Made

1. **File:** [`app.py`](app.py:383)
   - Changed metadata storage from JSON string to dictionary object

2. **File:** [`app.py`](app.py:445-457)
   - Added value escaping for special characters
   - Changed logical operator from `and` to `&&`
   - Added support for array fields using `ARRAY_CONTAINS`
   - Implemented universal filter expression that works for both scalar and array values

## Important Notes

- **Data Re-ingestion Required:** Existing data in Milvus was stored with the wrong format and must be re-ingested for filters to work correctly.
- **Collection Recreation:** Use the "Drop existing collection" option when re-ingesting to ensure clean data.
- **Filter Syntax:** Milvus JSON field filters use bracket notation: `metadata_json["field_name"]`
- **Operators:** Use `&&` for AND, `||` for OR in Milvus filter expressions

## Verification Steps

1. Drop and recreate the collection with the fixed code
2. Ingest your TXT file with document data
3. Navigate to Document Search tab
4. Enter a search query (e.g., "Pix")
5. Add filters to test:
   - Scalar field: Key = "tema", Value = "pix"
   - Array field: Key = "publico", Value = "pf"
6. Click Search
7. Verify that results are filtered correctly:
   - Shows documents with `tema: "pix"` in metadata
   - Shows documents where `publico` array contains "pf" (e.g., `["pf", "pj"]`)

## References

- Milvus JSON Field Documentation: https://milvus.io/docs/json_data_type.md
- Milvus Boolean Expression Rules: https://milvus.io/docs/boolean.md