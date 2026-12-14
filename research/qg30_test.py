import importlib.util
import unittest
from qg30 import classify, snapshots


class LineupTest(unittest.TestCase):
    def test_clocks(self):
        rows=[(b,b,t,t,False) for b,t in zip('abc',(-60000000,-40000000,-30000000))]
        self.assertEqual(classify(rows),(True,True,False))
        self.assertFalse(classify(rows[:2]+[('c','c',-29999999,0,False)])[1])
        self.assertFalse(classify(rows[1:]+[('a','a',-60000001,0,False)])[1])
        self.assertFalse(classify(rows[:2]+[('c','a',0,0,False)])[0])
        post=[(b,b,1,30000000,True) for b in 'abc']
        self.assertTrue(classify(rows+post)[2])
        self.assertFalse(classify(rows+post[:2]+[('d','c',1,2,True)])[2])

    @unittest.skipUnless(importlib.util.find_spec('duckdb'),'requires duckdb')
    def test_latest_and_identity(self):
        import duckdb
        db=duckdb.connect()
        db.execute("""create table ticks as select 'event' event_id,'game' game_id,
            7 player_id,'bases' market,1.5 as line,'bet365' book,'engine' engine,
            s as side,timestamp '2026-03-26 12:00:00' tweet_ts,
            timestamp '2026-03-26 11:59:59' ts,1.95 odds,false is_alt,false is_suspended
            from (values ('over'),('under')) t(s)""")
        def add(change):
            db.execute("insert into ticks select * replace ("+change+
                       ") from ticks where side='over' and ts < tweet_ts limit 1")
        self.assertEqual(len(snapshots(db)),1)
        add("tweet_ts+interval 31 second as ts, true as is_suspended")
        self.assertEqual(len(snapshots(db)),1)
        for c in ['true as is_alt','true as is_suspended','null as odds',
                  '2.11 as odds','null as is_suspended']:
            db.execute('begin')
            add(c)
            self.assertEqual(snapshots(db),[])
            db.execute('rollback')
        add("tweet_ts as ts, true as is_suspended")
        self.assertEqual(snapshots(db),[])
        db.execute("update ticks set ts=tweet_ts+interval 30 second, is_suspended=false")
        self.assertTrue(snapshots(db)[0][-1])
        for col,value in [('game_id',"'other'"),('player_id','8'),('line','2.5'),('book',"'caesars'")]:
            db.execute('begin')
            db.execute(f"update ticks set {col}={value} where side='under'")
            self.assertEqual(snapshots(db),[])
            db.execute('rollback')
