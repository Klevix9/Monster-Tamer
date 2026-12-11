"""Verify durable completion against an isolated Docker Compose stack (no volumes are removed)."""

import argparse
import json
import ssl
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compose', required=True)
    parser.add_argument('--project', required=True)
    parser.add_argument('--ca', required=True)
    parser.add_argument('--host', default='https://127.0.0.1:8443')
    args = parser.parse_args()
    tls = ssl.create_default_context(cafile=args.ca)
    token = None

    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        req = urllib.request.Request(args.host + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, context=tls, timeout=15) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            raw = error.read()
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                body = {"error": "upstream_unavailable"}
            return error.code, body

    def require(status, result, expected):
        if status != expected:
            raise RuntimeError(f'Expected {expected}, got {status}: {result}')
        return result

    compose = ['docker', 'compose', '-p', args.project, '-f', str(Path(args.compose).resolve())]

    def control(*parts):
        subprocess.run([*compose, *parts], check=True, capture_output=True, text=True)

    user = 'recovery' + uuid.uuid4().hex[:10]
    credentials = {'username': user, 'password': 'Recovery@123'}
    require(*call('POST', '/auth/register', credentials), 201)
    token = require(*call('POST', '/auth/login', credentials), 200)['access_token']
    starter = require(*call('POST', '/collection/starter', {'monster_id': 'mon-001'}), 201)
    team = require(*call('POST', '/teams', {'name': 'Recovery', 'members': [starter['owned_id']]}), 201)
    run = require(*call('POST', '/encounters/pebble-path/runs', {'team_id': team['team_id']}), 201)
    run_id = run['run_id']
    try:
        control('stop', 'ownership', 'historian')
        result = require(*call('POST', f'/runs/{run_id}/resolve'), 200)
        if result['status'] != 'success' or result['reward']['status'] != 'pending':
            raise RuntimeError('Expected a saved win with pending reward during the outage')
        print('Saved success while Ownership and Historian were unavailable; reward is pending.')
        control('restart', 'encounter')
    finally:
        control('start', 'ownership', 'historian')
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            status, result = call('GET', f'/runs/{run_id}')
            _, collection = call('GET', '/collection')
            history_status, history = call('GET', f'/history/{run_id}')
            if status == 200 and result.get('reward', {}).get('status') == 'granted' and history_status == 200:
                break
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(2)
    else:
        raise RuntimeError('Completion did not recover within 90 seconds')
    rewards = [m for m in collection if m['source'] == 'encounter']
    if len(rewards) != 1 or history['status'] != 'success':
        raise RuntimeError('Reward/history did not agree after recovery')
    require(*call('POST', f'/runs/{run_id}/resolve'), 409)
    for _ in range(3):
        require(*call('GET', f'/runs/{run_id}'), 200)
    entries = require(*call('GET', '/history'), 200)
    collection = require(*call('GET', '/collection'), 200)
    if len(entries) != 1 or len(collection) != 2:
        raise RuntimeError('Retry created duplicate progress')
    print('PASS: result survived Encounter restart; exactly one reward and history entry; repeat resolve refused.')


if __name__ == '__main__':
    main()
