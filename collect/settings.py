BOT_NAME = "collect"
SPIDER_MODULES = ["collect.spiders"]
NEWSPIDER_MODULE = "collect.spiders"

ROBOTSTXT_OBEY = False  # public JSON APIs, not HTML pages
USER_AGENT = "pipeline-vagas/0.1 (personal study project)"
CONCURRENT_REQUESTS_PER_DOMAIN = 2
DOWNLOAD_DELAY = 1.0
AUTOTHROTTLE_ENABLED = True
RETRY_TIMES = 3
HTTPERROR_ALLOW_ALL = True  # the spider decides what is an error (Lever's 404 etc.)

ITEM_PIPELINES = {"collect.pipelines.RawJsonlPipeline": 100}
RAW_DIR = "data/raw"
COMPANIES_FILE = "companies.yaml"
HIMALAYAS_MAX_PAGES = 5  # 20 jobs per page; the whole feed has >100k

DOWNLOAD_WARNSIZE = 128 * 1024 * 1024  # tsmg's Lever board is 35 MB
MEMUSAGE_ENABLED = False  # needs psutil on Windows
FEED_EXPORT_ENCODING = "utf-8"
REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
