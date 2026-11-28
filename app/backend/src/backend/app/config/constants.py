DEFAULT_MODEL_ID = 'qwen/qwen3.8-27b'
CANONICAL_PROVIDERS = {'lm_studio'}
PROVIDER_DISPLAY_NAMES = {'lm_studio': 'LM Studio'}
CANONICAL_RETRIEVAL_MODES = {'lexical', 'hybrid'}
LEGACY_RETRIEVAL_MODE_ALIASES = {
    'semantic_chunks': 'lexical',
    'baseline': 'lexical',
    'hybrid_experimental': 'hybrid',
}
