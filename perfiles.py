"""Bibliotecas independientes y conversión de la configuración original."""

from copy import deepcopy
import re


def with_profiles(config):
    if config.get('version') == 2:
        return deepcopy(config)
    return {'version': 2, 'repository': config['repository'], 'branch': config.get('branch', 'main'),
            'public_base': config['public_base'], 'default_profile': 'principal',
            'profiles': [{'id': 'principal', 'name': 'Persona 1', 'sources': deepcopy(config.get('sources', [])),
                          'combined': deepcopy(config.get('combined', {'limit': 100, 'order': 'recent'}))}]}


def collection(config, profile):
    return {'version': 1, 'repository': config['repository'], 'public_base': config['public_base'].rstrip('/') + '/p/' + profile['id'] + '/',
            'sources': profile['sources'], 'combined': profile.get('combined', {'limit': 100, 'order': 'recent'})}


def validate_profiles(config, validate_collection):
    if config.get('version') != 2 or not isinstance(config.get('profiles'), list) or not 1 <= len(config['profiles']) <= 10:
        raise ValueError('Configura entre 1 y 10 bibliotecas')
    identifiers = set()
    for profile in config['profiles']:
        identifier = profile.get('id', '')
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,39}', identifier) or identifier in identifiers:
            raise ValueError('Cada biblioteca necesita un identificador único válido')
        identifiers.add(identifier)
        if not isinstance(profile.get('name'), str) or not profile['name'].strip() or len(profile['name']) > 100:
            raise ValueError('Cada biblioteca necesita un nombre de hasta 100 caracteres')
        validate_collection(collection(config, profile))
    if config.get('default_profile') not in identifiers:
        raise ValueError('La biblioteca principal debe existir')
    return config
