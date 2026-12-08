import hashlib, json, sqlite3, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import closing
import test_console

class Inbox(unittest.TestCase):
    setUp=test_console.Console.setUp
    def test_pending_and_history_use_final_receipts_only(self):
        path=Path(self.tmp.name)/'cards.db'
        with closing(sqlite3.connect(path)) as db:
            db.executescript("CREATE TABLE cards(card_id,project,aid,digest,title,body,cands,state,created_at,updated_at); CREATE TABLE receipts(card_id,action,created_at);")
            for i,state,act in [(1,'open',None),(2,'consumed','approve'),(3,'claimed','approve'),(4,'consumed','deny'),(5,'disabled',None)]:
                db.execute('INSERT INTO cards VALUES(?,?,?,?,?,?,?,?,?,?)',(str(i),'app','A'+str(i),'a'*64,'Task','Scope','[]',state,1,1))
                if act: db.execute('INSERT INTO receipts VALUES(?,?,?)',(str(i),act,1))
            db.commit()
        with patch.object(self.m,'approval_paths',return_value=(path,Path(self.tmp.name)),create=True):
            for group,ids in [('pending',['1']),('approved',['2']),('other',['5','4','3'])]:
                r=self.client.get('/approvals',params=dict(instance='fixture',group=group)); self.assertEqual(r.status_code,200); self.assertEqual([x['card_id'] for x in r.json()['rows']],ids);self.assertFalse(r.json()['can_decide'])

    def test_owner_decision_is_scoped_and_archived(self):
        import os,pwd
        tmp=Path(self.tmp.name); p=tmp/'orch/app';p.mkdir(parents=True);(p/'.lock').touch();(p/'decisions.md').touch();(p/'decisions.md').chmod(0o660); raw='## A4 — Example\n- **What:** Review the fixture.';(p/'pending.md').write_text(raw+'\n'); cards=tmp/'cards.db'
        digest=hashlib.sha256(json.dumps(['app','A4',raw,[]],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        with closing(sqlite3.connect(cards)) as db:
            db.executescript('CREATE TABLE cards(card_id PRIMARY KEY,project,aid,digest,title,body,cands,state,created_at,updated_at,display_synced);CREATE TABLE receipts(receipt_id PRIMARY KEY,card_id UNIQUE,action,actor_id,created_at);');db.execute('INSERT INTO cards VALUES(?,?,?,?,?,?,?,?,?,?,?)',('card1','app','A4',digest,'Example',raw,'[]','open',1,1,1));db.commit()
        self.inst['status']='running'; body=dict(instance='fixture',project='app',card='card1',aid='A4',digest=digest,decision='approve',ticket=self.m.approval_ticket(self.inst));acct=pwd.getpwuid(os.getuid())
        with patch.object(self.m,'approval_paths',return_value=(cards,tmp)),patch.object(self.m,'installation',return_value=(tmp,'',acct.pw_name)),patch.object(self.m,'registry',return_value={'app':{'enabled':True,'orchestrated':True}}),patch.object(self.m,'approval_root',return_value=tmp/'orch',create=True):
            post=lambda b:self.client.post('/approvals/decide',json=b)
            self.assertEqual(post(body).status_code,403)
            with patch.object(self.m,'owner_access',return_value=True):
                self.assertEqual(post(dict(body,ticket='bad')).status_code,403); (p/'pending.md').write_text(raw+' EDITED');self.assertEqual(post(body).status_code,409);self.assertEqual((p/'decisions.md').read_text(),'');(p/'pending.md').write_text(raw)
                self.assertEqual(post(body).status_code,200);self.assertEqual(post(body).status_code,200);self.assertEqual(post(dict(body,decision='deny')).status_code,409);self.assertEqual((p/'decisions.md').read_text().count('approve A4'),1);self.assertIn('Hermes Desktop',(p/'decisions.md').read_text()); self.assertEqual(self.client.get('/approvals?instance=fixture&group=approved').json()['rows'][0]['aid'],'A4')

    def test_owner_requires_trusted_binding_and_verified_session(self):
        import os
        if os.getuid()!=0:self.skipTest('root-owned marker test')
        etc=Path(self.tmp.name); marker=etc/'desktop-approval-owner'; marker.write_text('test-owner'); inst={'status':'running'}
        def ok(provider,user):return self.m.owner_access(SimpleNamespace(state=SimpleNamespace(session=SimpleNamespace(provider=provider,user_id=user))),etc,inst)
        self.assertTrue(ok('basic','test-owner'));self.assertFalse(ok('basic','other'));self.assertFalse(ok('oauth','test-owner'));marker.chmod(0o666);self.assertFalse(ok('basic','test-owner'));marker.unlink();marker.symlink_to('/dev/null');self.assertFalse(ok('basic','test-owner'))
