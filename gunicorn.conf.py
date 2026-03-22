import os

bind         = f"0.0.0.0:{os.environ.get('PORT', 5000)}"
workers      = 1
worker_class = "eventlet"
timeout      = 300       # 5 minutes — handles large Excel imports
keepalive    = 5
loglevel     = "info"
errorlog     = "-"
accesslog    = "-"
