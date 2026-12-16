BOT_NAME = "coleta"
SPIDER_MODULES = ["coleta.spiders"]
NEWSPIDER_MODULE = "coleta.spiders"

ROBOTSTXT_OBEY = False  # APIs JSON públicas, não páginas HTML
USER_AGENT = "pipeline-vagas/0.1 (projeto pessoal de estudo)"
CONCURRENT_REQUESTS_PER_DOMAIN = 2
DOWNLOAD_DELAY = 1.0
AUTOTHROTTLE_ENABLED = True
RETRY_TIMES = 3
HTTPERROR_ALLOW_ALL = True  # o spider decide o que é erro (404 do Lever etc.)

ITEM_PIPELINES = {"coleta.pipelines.RawJsonlPipeline": 100}
RAW_DIR = "data/raw"
EMPRESAS_FILE = "empresas.yaml"
HIMALAYAS_MAX_PAGINAS = 5  # 20 vagas por página; o feed inteiro tem >100 mil

DOWNLOAD_WARNSIZE = 128 * 1024 * 1024  # o board da tsmg no Lever tem 35 MB
MEMUSAGE_ENABLED = False  # precisa de psutil no Windows
FEED_EXPORT_ENCODING = "utf-8"
REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
