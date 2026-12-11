"""
logger - centrale logging van de monitoring server.

Alle modules gebruiken dezelfde logger, die schrijft naar logs/server.log
(roterend, max 3 x 2 MB) en naar de console (journalctl bij systemd).

Gebruik:
    from logger import log
    log.info("bericht")
"""
import logging
import os
from logging.handlers import RotatingFileHandler

import config


def get_logger(name="monitor-server"):
    """Maak (eenmalig) de logger aan en geef hem terug.

    :param name: naam van de logger
    :return: logging.Logger die naar bestand en console schrijft
    """
    logger = logging.getLogger(name)
    if logger.handlers:          # al ingesteld, niet dubbel toevoegen
        return logger
    os.makedirs(config.LOG_DIR, exist_ok=True)
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    fh = RotatingFileHandler(os.path.join(config.LOG_DIR, "server.log"),
                             maxBytes=2_000_000, backupCount=3)
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


#: De gedeelde logger voor de hele server.
log = get_logger()
