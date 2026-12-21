"""Delas av alla testfiler: en parkopplad klocka och en mottagare på 127.0.0.1 med simulerad dator."""
import os
from pathlib import Path

import pytest

from hjalp import ledig_port, nytt_cert, vanta
from simulering import LOKALT, LatsasDator, latsasnav

import identitet  # noqa: I100
import server as srv


@pytest.fixture(scope="session")
def mapp():
    return Path(os.environ["KLOCKMICK_MAPP"])


@pytest.fixture(scope="session")
def klockcert(mapp):
    identitet.skapa()
    cert = nytt_cert(mapp, "klocka")
    identitet.spara_klocka(cert[2])
    return cert


@pytest.fixture
def miljo(klockcert):
    """(dator, server, port, loggrader)"""
    dator, logg = LatsasDator(), []
    port = ledig_port()
    sv = srv.Server(identitet.tls_server(), identitet.klocka_der(), identitet.soknyckel(),
                    latsasnav(dator, logg.append), logg.append, port)
    sv.oppna(LOKALT)
    yield dator, sv, port, logg
    sv.stang()
    vanta(lambda: not dator.nere())
    assert not dator.nere(), "en tangent fastnade"
