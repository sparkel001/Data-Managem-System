"""Use the disposable write database created by pytest. libpq reads the caller's PGPASSFILE."""
import json
import os
import subprocess
import time
from pathlib import Path

import re
target = os.environ['FILMNOTE_WRITE_DB']
if not re.fullmatch(r'fn_write_[0-9a-f]{16}', target):
    raise ValueError("Invalid disposable database")
PSQL = 'psql' 
ARGS = [PSQL, '-X', '-w', '-qAt', '-v', 'ON_ERROR_STOP=1', '-v', 'VERBOSITY=verbose',
        '-h', '127.0.0.1', '-p', os.getenv('PGPORT','5432'), '-U', os.getenv('PGUSER','postgres'), '-d', target]
os.environ['PGCLIENTENCODING'] = 'UTF8'


class Session:
    def __init__(self):
        self.p = subprocess.Popen(ARGS, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding='utf-8')
        self.sql("SET statement_timeout='12s';")
        assert self.sql('SELECT current_database();') == [target]

    def send(self, statement):
        self.p.stdin.write(statement + '\n\\echo ND_DONE\n')
        self.p.stdin.flush()

    def receive(self):
        rows = []
        for line in self.p.stdout:
            line = line.rstrip()
            if line == 'ND_DONE':
                return rows
            rows.append(line)
        raise RuntimeError(rows)

    def sql(self, statement):
        self.send(statement)
        return self.receive()

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=15)


def main():
    a, b = Session(), Session()
    seeded = False
    try:
        bpid = int(b.sql('SELECT pg_backend_pid();')[0])
        print('sessions', a.sql('SELECT pg_backend_pid();')[0], bpid, flush=True)
        # All parent insertions succeed together or none are committed.
        a.sql("""BEGIN;
        INSERT INTO users(id,username,nickname,password_hash) OVERRIDING SYSTEM VALUE
          VALUES (-8001,'ndv_conc_8001','concurrent A','fixture'),
                 (-8002,'ndv_conc_8002','concurrent B','fixture');
        INSERT INTO movies(id,title,release_year,synopsis) OVERRIDING SYSTEM VALUE
          VALUES (-8001,'concurrency fixture',2020,'fixture');
        INSERT INTO reviews(id,user_id,movie_id,content) OVERRIDING SYSTEM VALUE
          VALUES (-8001,-8002,-8001,'fixture');
        COMMIT;""")
        seeded = True
        rating = """INSERT INTO ratings(user_id,movie_id,stars) VALUES(-8001,-8001,%d)
          ON CONFLICT(user_id,movie_id) DO UPDATE SET stars=EXCLUDED.stars RETURNING stars;"""
        like = """INSERT INTO review_likes(review_id,user_id) VALUES(-8001,-8001)
          ON CONFLICT(review_id,user_id) DO NOTHING RETURNING user_id;"""
        follow = """INSERT INTO follows(follower_id,followee_id) VALUES(-8001,-8002)
          ON CONFLICT(follower_id,followee_id) DO NOTHING RETURNING follower_id;"""
        for name, first, second, check, expected in [
            ('CC01', rating % 2, rating % 5, 'SELECT count(*),max(stars) FROM ratings WHERE user_id=-8001 AND movie_id=-8001;', '1|5'),
            ('CC02', like, like, 'SELECT count(*) FROM review_likes WHERE review_id=-8001 AND user_id=-8001;', '1'),
            ('CC03', follow, follow, 'SELECT count(*) FROM follows WHERE follower_id=-8001 AND followee_id=-8002;', '1')]:
            first_rows = a.sql('BEGIN; ' + first)
            b.send('BEGIN; ' + second)
            deadline = time.monotonic() + 5
            while a.sql(f'SELECT pg_backend_pid()=ANY(pg_blocking_pids({bpid}));') != ['t']:
                if time.monotonic() > deadline:
                    raise RuntimeError(f'{name}: no observed lock wait')
                time.sleep(0.04)
            a.sql('COMMIT;')
            second_rows = b.receive()
            actual = b.sql(check)
            b.sql('ROLLBACK;')
            ok = actual == [expected] and second_rows == (['5'] if name=='CC01' else [])
            print(json.dumps(dict(id=name, blocked=True, first=first_rows, second=second_rows,
                                  actual=actual, expected=expected, passed=ok)),flush=True)
            assert ok
    finally:
        # Closing both clients also releases locks following a test error.
        b.close()
        a.close()
        if seeded:
            with_cleanup = Session()
            try:
                print('cleanup', with_cleanup.sql("""BEGIN;
                  DELETE FROM movies WHERE id=-8001 AND title='concurrency fixture';
                  DELETE FROM users WHERE (id,username) IN
                    ((-8001,'ndv_conc_8001'),(-8002,'ndv_conc_8002'));
                  COMMIT;
                  SELECT (SELECT count(*) FROM users WHERE id IN (-8001,-8002)),
                         (SELECT count(*) FROM movies WHERE id=-8001),
                         (SELECT count(*) FROM reviews WHERE id=-8001);"""),flush=True)
            finally:
                with_cleanup.close()


if __name__ == '__main__':
    main()
