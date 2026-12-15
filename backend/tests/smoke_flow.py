"""End-to-end check of the main business rules on a fresh database (run with DATABASE_URL set)."""
from fastapi.testclient import TestClient
from app.db import reset_database
from app.main import app
reset_database(); c = TestClient(app)
def H(l, p):
    pend = {'Authorization': 'Bearer ' + c.post('/auth/login', json={'login': l, 'password': p}).json()['token']}
    d = c.post('/auth/second-step/code/send', headers=pend).json()
    return {'Authorization': 'Bearer ' + c.post('/auth/second-step/code/verify', headers=pend, json={'code': d['demo_code'], 'challenge_token': d['challenge_token']}).json()['token']}
om, ra, sl, en, ch, fi, md = H('OWN-1047', 'Omar#2026'), H('OWN-1063', 'Rana#2026'), H('SLS-118', 'Glass#2026'), H('ENG-204', 'Glass#2026'), H('CHF-001', 'Glass#2026'), H('FIN-207', 'Glass#2026'), H('MD-001', 'Glass#2026')
r = c.get('/state', headers=ra).json(); print('Rana notices after auto jobs:', [n['k'][:70] for n in r['notices']][:2])
m = c.get('/state', headers=md).json(); print('mgmt delayLog', m['delayLog'])
t = c.post('/owner/requests', headers=om, json={'unit': 'KH-V07', 'type': 'question', 'subject': 'Test', 'text': 'Hello'}).json()['id']
print('reply', c.post(f'/requests/{t}/reply', headers=sl, json={'text': 'Hi Omar'}).json(), '| sales close ->', c.post(f'/requests/{t}/close', headers=sl).status_code, '| owner close ->', c.post(f'/requests/{t}/close', headers=om).json())
print('Rana replying to Omar request ->', c.post(f'/requests/{t}/reply', headers=ra, json={'text': 'x'}).status_code)
st = c.get('/state', headers=ch).json(); rv = [x for x in st['reports'] if x['status'] == 'review']; print('to review', len(rv))
print('confirm', c.post(f"/chief/reports/{rv[0]['id']}/confirm", headers=ch).json())
print('engineer report', c.post('/engineer/reports', headers=en, data={'unit': 'KH-V07', 'option': '4'}, files=[('photos', ('a.jpg', b'fakejpg', 'image/jpeg'))]).json())
print('engineer reporting on other engineer unit ->', c.post('/engineer/reports', headers=en, data={'unit': 'TG-V03', 'option': '1'}).status_code)
print('weights 90% ->', c.put('/chief/standards/A/milestones', headers=ch, json={'names': ['a'] * 10, 'weights': [9] * 10, 'months': [1] * 10}).json())
s = c.post('/sales/sell', headers=sl, json={'unit': 'KH-V10', 'contract': 'KP-2026-0999', 'plan': 'P6Q', 'price': 7650000, 'owner': 'new', 'name': 'Laila Hamdy', 'national_id': '29801010112345', 'mobile': '01001112233', 'email': 'laila@example.com'}).json(); print('sell', s)
print('sell again ->', c.post('/sales/sell', headers=sl, json={'unit': 'KH-V10', 'contract': 'KP-2026-0998', 'plan': 'P6Q', 'price': 1, 'owner': 'OWN-1047'}).json())
print('plan not allowed ->', c.post('/sales/sell', headers=sl, json={'unit': 'TG-V06', 'contract': 'X1', 'plan': 'P10Q', 'price': 1, 'owner': 'OWN-1047'}).json())
print('pending token cannot read data ->', c.get('/state', headers={'Authorization': 'Bearer ' + c.post('/auth/login', json={'login': 'OWN-1047', 'password': 'Omar#2026'}).json()['token']}).status_code)
print('new owner signs up ->', c.post('/auth/signup/complete', json={'owner_id': s['owner_id'], 'access_code': s['access_code'], 'national_id': '29801010112345', 'password': 'Laila#2026'}).status_code)
i = [x for x in c.get('/state', headers=fi).json()['inst'] if x['status'] == 'due'][0]['id']; print('received', c.post(f'/finance/installments/{i}/received', headers=fi).json())
print('owner marking paid ->', c.post(f'/finance/installments/{i}/received', headers=om).status_code)
x = [e for e in c.get('/state', headers=md).json()['extras'] if e['mgmt'] == 'pending'][0]['id']; print('decide', c.post(f'/mgmt/change-requests/{x}/decide', headers=md, json={'decision': 'approved', 'extra_cost': 15000, 'note': 'ok'}).json())
print('owner answer', c.post(f'/change-requests/{x}/owner-answer', headers=om, json={'answer': 'approved'}).json())
print('blueprint', c.post('/chief/projects/TG/blueprint', headers=ch, json={'type_id': 'C', 'count': 3, 'first_plot': 30, 'start': '2027-01-15'}).json())
print('project', c.post('/mgmt/projects', headers=md, json={'name': 'Kandil Bay', 'city': 'North Coast', 'branch_name': 'NC2', 'branch_address': 'x', 'start': '2027-01-01', 'delivery': '2030-01-01', 'types': ['A']}).json())
print('paths', len(c.get('/openapi.json').json()['paths']))
