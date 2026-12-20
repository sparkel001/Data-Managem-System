def inventory(conn):
    queries = {
        "columns": """SELECT t.relname,a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull,
                       a.attidentity,pg_get_expr(d.adbin,d.adrelid)
                       FROM pg_attribute a JOIN pg_class t ON t.oid=a.attrelid
                       LEFT JOIN pg_attrdef d ON d.adrelid=t.oid AND d.adnum=a.attnum
                       WHERE t.relnamespace='public'::regnamespace AND t.relkind='r'
                       AND a.attnum>0 AND NOT a.attisdropped ORDER BY 1,a.attnum""",
        "keys": """SELECT conname,pg_get_constraintdef(oid) FROM pg_constraint
                   WHERE connamespace='public'::regnamespace ORDER BY 1""",
        "indexes": """SELECT indexdef FROM pg_indexes WHERE schemaname='public' AND NOT EXISTS
                      (SELECT FROM pg_constraint WHERE conname=indexname) ORDER BY 1""",
        "triggers": """SELECT pg_get_triggerdef(g.oid) FROM pg_trigger g JOIN pg_class t ON t.oid=g.tgrelid
                       WHERE NOT g.tgisinternal AND t.relnamespace='public'::regnamespace ORDER BY 1""",
        "views": "SELECT viewname,definition FROM pg_views WHERE schemaname='public' ORDER BY 1",
    }
    return {name: conn.execute(q).fetchall() for name, q in queries.items()}
