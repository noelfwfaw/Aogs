import importlib.metadata
import importlib.util
import os
import sys

from module.logger import logger

"""
Lightweight pkg_resources shim for adbutils/uiautomator2 on Python 3.12.

Uses standard library `importlib.metadata` instead of scanning site-packages
or importing the slow/deprecated `pkg_resources` package.
"""
try:
    sys.modules['pkg_resources'] = sys.modules['module.device.pkg_resources']
except KeyError:
    logger.error('Patch pkg_resources failed, patch module does not exists')


class FakeDistributionObject:
    def __init__(self, dist, version):
        self.dist = dist
        self.version = version

    def __str__(self):
        return f'{self.__class__.__name__}({self.dist}={self.version})'

    __repr__ = __str__


class DistributionNotFound(Exception):
    pass


def resource_filename(package_or_requirement, resource_name):
    spec = importlib.util.find_spec(package_or_requirement)
    if spec and spec.submodule_search_locations:
        base = next(iter(spec.submodule_search_locations))
        return os.path.abspath(os.path.join(base, resource_name))
    return None


def get_distribution(dist):
    """Return a distribution object with `.version` via `importlib.metadata`."""
    name = str(dist).split('[')[0].split('=')[0].split('<')[0].split('>')[0].strip()
    try:
        version = importlib.metadata.version(name)
        return FakeDistributionObject(name, version)
    except importlib.metadata.PackageNotFoundError:
        if name == 'adbutils':
            return FakeDistributionObject('adbutils', '0.11.0')
        if name == 'uiautomator2':
            return FakeDistributionObject('uiautomator2', '2.16.17')
        raise DistributionNotFound(name)
