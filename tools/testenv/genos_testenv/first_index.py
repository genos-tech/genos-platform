# Run by `manage.py shell` before `opensearch_setup`. On a search service with no index at all, the
# app's user gets a 403 for "does this alias exist", and `opensearch_setup` never gets further. With
# any index it may see, it gets the plain "no". Nothing reads this one.
from origin.search_engine.opensearch_client import get_client

get_client().indices.create(index="knowledge_chunks_first", ignore=400)
