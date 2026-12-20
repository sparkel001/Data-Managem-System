\set ON_ERROR_STOP on
\set VERBOSITY verbose
\pset format unaligned
\pset tuples_only on
\pset pager off
BEGIN ISOLATION LEVEL REPEATABLE READ;
SET LOCAL search_path TO public, pg_catalog;
SET LOCAL timezone TO 'UTC';
SET LOCAL lock_timeout TO '5s';
DO $guard$
DECLARE t text; occupied boolean;
BEGIN
 IF current_database() !~ '^fn_write_[0-9a-f]{16}$' THEN RAISE EXCEPTION 'wrong database'; END IF;
 FOR t IN SELECT unnest(ARRAY['users','movies','reviews','external_reviews','lists','tags','people']) LOOP
   EXECUTE format('SELECT EXISTS(SELECT 1 FROM %I WHERE id BETWEEN -9999 AND -1)', t) INTO occupied;
   IF occupied THEN RAISE EXCEPTION 'fixture ID range occupied in %', t; END IF;
 END LOOP;
END $guard$;
\echo CATALOG
SELECT json_build_object(
 'tables',(SELECT jsonb_object_agg(t.relname,(SELECT jsonb_object_agg(a.attname,format_type(a.atttypid,a.atttypmod)) FROM pg_attribute a WHERE a.attrelid=t.oid AND a.attnum>0 AND NOT a.attisdropped)) FROM pg_class t WHERE t.relnamespace='public'::regnamespace AND t.relkind='r'),
 'constraints',(SELECT jsonb_agg(jsonb_build_array(c.conrelid::regclass::text,c.contype,c.conname,pg_get_constraintdef(c.oid)) ORDER BY c.conname) FROM pg_constraint c WHERE c.connamespace='public'::regnamespace AND c.conrelid<>0),
 'indexes',(SELECT jsonb_agg(jsonb_build_array(i.indexrelid::regclass::text,i.indisunique,pg_get_indexdef(i.indexrelid),EXISTS (SELECT FROM pg_constraint c WHERE c.conindid=i.indexrelid AND c.contype IN ('u','p')))) FROM pg_index i JOIN pg_class t ON t.oid=i.indrelid WHERE t.relnamespace='public'::regnamespace),
 'triggers',(SELECT jsonb_agg(tgname ORDER BY tgname) FROM pg_trigger g JOIN pg_class t ON t.oid=g.tgrelid WHERE t.relnamespace='public'::regnamespace AND NOT tgisinternal),
 'views',(SELECT jsonb_agg(viewname ORDER BY viewname) FROM pg_views WHERE schemaname='public'),
 'trgm',(SELECT extversion FROM pg_extension WHERE extname='pg_trgm'),
 'baseline',(SELECT count(*) FROM ratings),
 'server',version(),'database',current_database(),'role',current_user,'time',clock_timestamp()
);
\echo FIXTURES
-- Explicit negative identity values avoid advancing application sequences.
INSERT INTO users (id,username,nickname,password_hash) OVERRIDING SYSTEM VALUE
SELECT i, 'ndv_1211_'||abs(i), 'tester'||abs(i), 'test-only' FROM generate_series(-15,-11) i;
INSERT INTO movies (id,title,release_year,synopsis) OVERRIDING SYSTEM VALUE
SELECT i, 'ndv%_1211', 2020, 'transactional fixture' FROM generate_series(-24,-21) i;
INSERT INTO people (id,name) OVERRIDING SYSTEM VALUE VALUES (-31,'fixture person');
INSERT INTO tags (id,name) OVERRIDING SYSTEM VALUE VALUES (-41,'ndv_tag_a'),(-42,'ndv_tag_b');
INSERT INTO movie_credits VALUES (-21,-31,'director',1),(-21,-31,'actor',1);
INSERT INTO movie_tags VALUES (-21,-41),(-21,-42),(-22,-41),(-22,-42),(-23,-41);
INSERT INTO external_reviews (id,movie_id,content,published_at) OVERRIDING SYSTEM VALUE
VALUES (-61,-21,'external-a','2020-01-01'),(-62,-21,'external-b','2020-01-01');
INSERT INTO source_movie_stats VALUES (-21,8.5,100,'2020-01-01');
INSERT INTO lists (id,user_id,title,created_at) OVERRIDING SYSTEM VALUE
VALUES (-71,-11,'two items','2020-01-01'),(-72,-11,'empty','2020-01-01');
INSERT INTO list_items(list_id,movie_id,added_at) VALUES (-71,-21,'2020-01-01'),(-71,-22,'2020-01-01');
INSERT INTO user_movie_status VALUES (-11,-21,'watched','2020-01-01'),(-11,-22,'watched','2020-01-01');
INSERT INTO follows(follower_id,followee_id,created_at) VALUES
(-12,-11,'2020-01-01'),(-12,-13,'2020-01-01'),(-13,-11,'2020-01-01');

-- Each deliberate failure is isolated by the inner PL/pgSQL subtransaction.
CREATE FUNCTION pg_temp.probe(label text, wanted text, statement text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE code text := '00000'; msg text := 'completed';
BEGIN
 BEGIN EXECUTE statement;
 EXCEPTION WHEN OTHERS THEN GET STACKED DIAGNOSTICS code=RETURNED_SQLSTATE,msg=MESSAGE_TEXT;
 END;
 RETURN jsonb_build_object('id',label,'sql',statement,'expected',wanted,'actual',code,'message',msg,'pass',code=wanted);
END $$;
CREATE FUNCTION pg_temp.observe(label text, wanted jsonb, got jsonb) RETURNS jsonb
LANGUAGE sql AS $$ SELECT jsonb_build_object('id',label,'expected',$2,'actual',$3,'pass',$2 IS NOT DISTINCT FROM $3) $$;
\echo TESTS
SELECT pg_temp.observe('U01','5'::jsonb,(SELECT to_jsonb(count(*)) FROM users WHERE id BETWEEN -15 AND -11));
SELECT pg_temp.probe('C01','23505',$case$INSERT INTO users(id,username,nickname,password_hash) OVERRIDING SYSTEM VALUE VALUES(-99,'NDV_1211_11','dup','test')$case$);
SELECT pg_temp.observe('V00','[null,0,0,0,0,0,0]'::jsonb,(SELECT to_jsonb(ARRAY[avg_rating,rating_count,star_1_count,star_2_count,star_3_count,star_4_count,star_5_count]) FROM v_movie_rating_stats WHERE movie_id=-21));
INSERT INTO ratings(user_id,movie_id,stars,created_at) SELECT i,-21,abs(i)-10,'2020-01-01' FROM generate_series(-15,-11) i;
SELECT pg_temp.observe('V01','[3,5,1,1,1,1,1]'::jsonb,(SELECT to_jsonb(ARRAY[avg_rating,rating_count,star_1_count,star_2_count,star_3_count,star_4_count,star_5_count]) FROM v_movie_rating_stats WHERE movie_id=-21));
SELECT pg_temp.probe('C02','23505',$case$INSERT INTO ratings(user_id,movie_id,stars) VALUES(-11,-21,4)$case$);
SELECT pg_temp.probe('C03','23514',$case$INSERT INTO ratings(user_id,movie_id,stars) VALUES(-11,-23,0)$case$);
SELECT pg_temp.probe('C04','23514',$case$INSERT INTO ratings(user_id,movie_id,stars) VALUES(-11,-23,6)$case$);
INSERT INTO reviews(id,user_id,movie_id,content,created_at) OVERRIDING SYSTEM VALUE VALUES(-51,-11,-21,'old review','2020-01-02'),(-52,-11,-21,'new review','2020-01-03');
INSERT INTO ratings(user_id,movie_id,stars,created_at) VALUES(-11,-22,3,'2020-01-04');
SELECT pg_temp.observe('A01','[["rating",-22,null,"2020-01-04 00:00:00.000000"],["review",-21,-52,"2020-01-03 00:00:00.000000"],["review",-21,-51,"2020-01-02 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"]]'::jsonb,(SELECT jsonb_agg(jsonb_build_array(activity_type,movie_id,review_id,to_char(activity_at,'YYYY-MM-DD HH24:MI:SS.US')) ORDER BY activity_at DESC,actor_id,movie_id,activity_type,review_id) FROM v_following_activity WHERE viewer_id=-12));
INSERT INTO ratings(user_id,movie_id,stars) VALUES(-11,-21,5) ON CONFLICT(user_id,movie_id) DO UPDATE SET stars=EXCLUDED.stars;
SELECT pg_temp.observe('V02','[3.8,5,0,1,1,1,2]'::jsonb,(SELECT to_jsonb(ARRAY[avg_rating,rating_count,star_1_count,star_2_count,star_3_count,star_4_count,star_5_count]) FROM v_movie_rating_stats WHERE movie_id=-21));
UPDATE reviews SET content='edited review' WHERE id=-51;
SELECT pg_temp.observe('A02','[["rating",-22,null,"2020-01-04 00:00:00.000000"],["review",-21,-52,"2020-01-03 00:00:00.000000"],["review",-21,-51,"2020-01-02 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"]]'::jsonb,(SELECT jsonb_agg(jsonb_build_array(activity_type,movie_id,review_id,to_char(activity_at,'YYYY-MM-DD HH24:MI:SS.US')) ORDER BY activity_at DESC,actor_id,movie_id,activity_type,review_id) FROM v_following_activity WHERE viewer_id=-12));
SELECT pg_temp.observe('A03','[5,"edited review"]'::jsonb,(SELECT jsonb_build_array(max(stars) FILTER (WHERE actor_id=-11 AND movie_id=-21),max(content) FILTER (WHERE review_id=-51)) FROM v_following_activity WHERE viewer_id=-12));
DELETE FROM ratings WHERE user_id=-15 AND movie_id=-21;
SELECT pg_temp.observe('V03','[3.5,4,0,1,1,1,1]'::jsonb,(SELECT to_jsonb(ARRAY[avg_rating,rating_count,star_1_count,star_2_count,star_3_count,star_4_count,star_5_count]) FROM v_movie_rating_stats WHERE movie_id=-21));
INSERT INTO review_likes(review_id,user_id) VALUES(-51,-12);
SELECT pg_temp.probe('C05','23505',$case$INSERT INTO review_likes(review_id,user_id) VALUES(-51,-12)$case$);
SELECT pg_temp.probe('C06','23514',$case$INSERT INTO review_likes(review_id,user_id) VALUES(-51,-11)$case$);
SELECT pg_temp.probe('C07','23503',$case$INSERT INTO review_likes(review_id,user_id) VALUES(-9999,-11)$case$);
SELECT pg_temp.probe('C08','23505',$case$INSERT INTO follows(follower_id,followee_id) VALUES(-12,-11)$case$);
SELECT pg_temp.probe('C09','23514',$case$INSERT INTO follows(follower_id,followee_id) VALUES(-11,-11)$case$);
SELECT pg_temp.probe('C10','23514',$case$INSERT INTO user_movie_status(user_id,movie_id,status) VALUES(-11,-23,'invalid')$case$);
SELECT pg_temp.probe('C11','23503',$case$INSERT INTO ratings(user_id,movie_id,stars) VALUES(-11,-9999,3)$case$);
SELECT pg_temp.probe('C12','23503',$case$DELETE FROM people WHERE id=-31$case$);
SELECT pg_temp.probe('C13','23503',$case$DELETE FROM tags WHERE id=-41$case$);
INSERT INTO review_likes(review_id,user_id) VALUES(-51,-12) ON CONFLICT DO NOTHING;
SELECT pg_temp.observe('V04','1'::jsonb,(SELECT to_jsonb(like_count) FROM v_review_like_counts WHERE review_id=-51));
DELETE FROM review_likes WHERE review_id=-51 AND user_id=-12;
DELETE FROM review_likes WHERE review_id=-51 AND user_id=-12;
SELECT pg_temp.observe('V05','0'::jsonb,(SELECT to_jsonb(like_count) FROM v_review_like_counts WHERE review_id=-51));
SAVEPOINT follow_retry;
INSERT INTO follows(follower_id,followee_id) VALUES(-12,-11) ON CONFLICT DO NOTHING;
DELETE FROM follows WHERE follower_id=-12 AND followee_id=-11;
DELETE FROM follows WHERE follower_id=-12 AND followee_id=-11;
SELECT pg_temp.observe('T01','0'::jsonb,(SELECT to_jsonb(count(*)) FROM follows WHERE follower_id=-12 AND followee_id=-11));
ROLLBACK TO follow_retry;
SAVEPOINT list_batch;
INSERT INTO lists(id,user_id,title) OVERRIDING SYSTEM VALUE VALUES(-73,-11,'rollback');
SELECT pg_temp.probe('T02','23503',$case$INSERT INTO list_items(list_id,movie_id) VALUES(-73,-9999)$case$);
ROLLBACK TO list_batch;
SELECT pg_temp.observe('T03','0'::jsonb,(SELECT to_jsonb(count(*)) FROM lists WHERE id=-73));
INSERT INTO ratings(user_id,movie_id,stars) VALUES(-14,-23,3),(-14,-24,2),(-15,-24,4);
\echo PREPARE
\ir ../sql/analysis_queries.sql
SELECT pg_temp.observe('Q01S','["text","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_search'));
CREATE TEMP TABLE capture_Q01 ON COMMIT DROP AS EXECUTE nd_search('ndv%_1211',100,0);
SELECT pg_temp.observe('Q01','[-24,-23,-22,-21]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q01));
CREATE TEMP TABLE capture_Q01P1 ON COMMIT DROP AS EXECUTE nd_search('ndv%_1211',1,0);
SELECT pg_temp.observe('Q01P1','[-24]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q01P1));
CREATE TEMP TABLE capture_Q01P2 ON COMMIT DROP AS EXECUTE nd_search('ndv%_1211',1,1);
SELECT pg_temp.observe('Q01P2','[-23]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q01P2));
SELECT pg_temp.observe('Q02S','["bigint","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_tag'));
CREATE TEMP TABLE capture_Q02 ON COMMIT DROP AS EXECUTE nd_tag(-41,100,0);
SELECT pg_temp.observe('Q02','[-23,-22,-21]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q02));
CREATE TEMP TABLE capture_Q02P1 ON COMMIT DROP AS EXECUTE nd_tag(-41,1,0);
SELECT pg_temp.observe('Q02P1','[-23]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q02P1));
CREATE TEMP TABLE capture_Q02P2 ON COMMIT DROP AS EXECUTE nd_tag(-41,1,1);
SELECT pg_temp.observe('Q02P2','[-22]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q02P2));
SELECT pg_temp.observe('Q03S','["bigint[]","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_any_tags'));
CREATE TEMP TABLE capture_Q03 ON COMMIT DROP AS EXECUTE nd_any_tags(ARRAY[-42,-41,-41]::bigint[],100,0);
SELECT pg_temp.observe('Q03','[-23,-22,-21]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q03));
CREATE TEMP TABLE capture_Q03P1 ON COMMIT DROP AS EXECUTE nd_any_tags(ARRAY[-42,-41,-41]::bigint[],1,0);
SELECT pg_temp.observe('Q03P1','[-23]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q03P1));
CREATE TEMP TABLE capture_Q03P2 ON COMMIT DROP AS EXECUTE nd_any_tags(ARRAY[-42,-41,-41]::bigint[],1,1);
SELECT pg_temp.observe('Q03P2','[-22]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q03P2));
SELECT pg_temp.observe('Q04S','["bigint[]","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_all_tags'));
CREATE TEMP TABLE capture_Q04 ON COMMIT DROP AS EXECUTE nd_all_tags(ARRAY[-42,-41,-41]::bigint[],100,0);
SELECT pg_temp.observe('Q04','[-22,-21]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q04));
CREATE TEMP TABLE capture_Q04P1 ON COMMIT DROP AS EXECUTE nd_all_tags(ARRAY[-42,-41,-41]::bigint[],1,0);
SELECT pg_temp.observe('Q04P1','[-22]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q04P1));
CREATE TEMP TABLE capture_Q04P2 ON COMMIT DROP AS EXECUTE nd_all_tags(ARRAY[-42,-41,-41]::bigint[],1,1);
SELECT pg_temp.observe('Q04P2','[-21]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q04P2));
SELECT pg_temp.observe('Q05S','["bigint"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_detail'));
CREATE TEMP TABLE capture_Q05 ON COMMIT DROP AS EXECUTE nd_detail(-21);
SELECT pg_temp.observe('Q05','[[-21,[{"id":-31,"name":"fixture person"}],[{"id":-31,"name":"fixture person"}],["ndv_tag_a","ndv_tag_b"],8.5,100]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,directors,actors,tags,source_score,vote_count) ORDER BY ctid),'[]'::jsonb) FROM capture_Q05));
SELECT pg_temp.observe('Q06S','["bigint"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_stats'));
CREATE TEMP TABLE capture_Q06 ON COMMIT DROP AS EXECUTE nd_stats(-21);
SELECT pg_temp.observe('Q06','[[-21,3.5,4,0,1,1,1,1]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(movie_id,avg_rating,rating_count,star_1_count,star_2_count,star_3_count,star_4_count,star_5_count) ORDER BY ctid),'[]'::jsonb) FROM capture_Q06));
SELECT pg_temp.observe('Q07S','["integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_ranking'));
CREATE TEMP TABLE capture_Q07 ON COMMIT DROP AS EXECUTE nd_ranking(100,0);
SELECT pg_temp.observe('Q07','[[-21,3.5,4],[-24,3,2],[-23,3,1],[-22,3,1]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,avg_rating,rating_count) ORDER BY ctid),'[]'::jsonb) FROM capture_Q07));
CREATE TEMP TABLE capture_Q07P1 ON COMMIT DROP AS EXECUTE nd_ranking(1,0);
SELECT pg_temp.observe('Q07P1','[[-21,3.5,4]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,avg_rating,rating_count) ORDER BY ctid),'[]'::jsonb) FROM capture_Q07P1));
CREATE TEMP TABLE capture_Q07P2 ON COMMIT DROP AS EXECUTE nd_ranking(1,1);
SELECT pg_temp.observe('Q07P2','[[-24,3,2]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,avg_rating,rating_count) ORDER BY ctid),'[]'::jsonb) FROM capture_Q07P2));
SELECT pg_temp.observe('Q08S','["bigint","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_reviews'));
CREATE TEMP TABLE capture_Q08 ON COMMIT DROP AS EXECUTE nd_reviews(-21,100,0);
SELECT pg_temp.observe('Q08','[[-52,"new review",0],[-51,"edited review",0]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,content,like_count) ORDER BY ctid),'[]'::jsonb) FROM capture_Q08));
CREATE TEMP TABLE capture_Q08P1 ON COMMIT DROP AS EXECUTE nd_reviews(-21,1,0);
SELECT pg_temp.observe('Q08P1','[[-52,"new review",0]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,content,like_count) ORDER BY ctid),'[]'::jsonb) FROM capture_Q08P1));
CREATE TEMP TABLE capture_Q08P2 ON COMMIT DROP AS EXECUTE nd_reviews(-21,1,1);
SELECT pg_temp.observe('Q08P2','[[-51,"edited review",0]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,content,like_count) ORDER BY ctid),'[]'::jsonb) FROM capture_Q08P2));
SELECT pg_temp.observe('Q09S','["bigint","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_my_ratings'));
CREATE TEMP TABLE capture_Q09 ON COMMIT DROP AS EXECUTE nd_my_ratings(-11,100,0);
SELECT pg_temp.observe('Q09','[[-22,3],[-21,5]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(movie_id,stars) ORDER BY ctid),'[]'::jsonb) FROM capture_Q09));
CREATE TEMP TABLE capture_Q09P1 ON COMMIT DROP AS EXECUTE nd_my_ratings(-11,1,0);
SELECT pg_temp.observe('Q09P1','[[-22,3]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(movie_id,stars) ORDER BY ctid),'[]'::jsonb) FROM capture_Q09P1));
CREATE TEMP TABLE capture_Q09P2 ON COMMIT DROP AS EXECUTE nd_my_ratings(-11,1,1);
SELECT pg_temp.observe('Q09P2','[[-21,5]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(movie_id,stars) ORDER BY ctid),'[]'::jsonb) FROM capture_Q09P2));
SELECT pg_temp.observe('Q10S','["bigint","text","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_my_status'));
CREATE TEMP TABLE capture_Q10 ON COMMIT DROP AS EXECUTE nd_my_status(-11,'watched',100,0);
SELECT pg_temp.observe('Q10','[-22,-21]'::jsonb,(SELECT COALESCE(jsonb_agg(movie_id ORDER BY ctid),'[]'::jsonb) FROM capture_Q10));
CREATE TEMP TABLE capture_Q10P1 ON COMMIT DROP AS EXECUTE nd_my_status(-11,'watched',1,0);
SELECT pg_temp.observe('Q10P1','[-22]'::jsonb,(SELECT COALESCE(jsonb_agg(movie_id ORDER BY ctid),'[]'::jsonb) FROM capture_Q10P1));
CREATE TEMP TABLE capture_Q10P2 ON COMMIT DROP AS EXECUTE nd_my_status(-11,'watched',1,1);
SELECT pg_temp.observe('Q10P2','[-21]'::jsonb,(SELECT COALESCE(jsonb_agg(movie_id ORDER BY ctid),'[]'::jsonb) FROM capture_Q10P2));
SELECT pg_temp.observe('Q11S','["bigint","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_lists'));
CREATE TEMP TABLE capture_Q11 ON COMMIT DROP AS EXECUTE nd_lists(-11,100,0);
SELECT pg_temp.observe('Q11','[[-72,null],[-71,-22],[-71,-21]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,movie_id) ORDER BY ctid),'[]'::jsonb) FROM capture_Q11));
CREATE TEMP TABLE capture_Q11P1 ON COMMIT DROP AS EXECUTE nd_lists(-11,1,0);
SELECT pg_temp.observe('Q11P1','[[-72,null]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,movie_id) ORDER BY ctid),'[]'::jsonb) FROM capture_Q11P1));
CREATE TEMP TABLE capture_Q11P2 ON COMMIT DROP AS EXECUTE nd_lists(-11,1,1);
SELECT pg_temp.observe('Q11P2','[[-71,-22],[-71,-21]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,movie_id) ORDER BY ctid),'[]'::jsonb) FROM capture_Q11P2));
SELECT pg_temp.observe('Q12S','["bigint","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_following'));
CREATE TEMP TABLE capture_Q12 ON COMMIT DROP AS EXECUTE nd_following(-12,100,0);
SELECT pg_temp.observe('Q12','[-13,-11]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q12));
CREATE TEMP TABLE capture_Q12P1 ON COMMIT DROP AS EXECUTE nd_following(-12,1,0);
SELECT pg_temp.observe('Q12P1','[-13]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q12P1));
CREATE TEMP TABLE capture_Q12P2 ON COMMIT DROP AS EXECUTE nd_following(-12,1,1);
SELECT pg_temp.observe('Q12P2','[-11]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q12P2));
SELECT pg_temp.observe('Q13S','["bigint","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_fans'));
CREATE TEMP TABLE capture_Q13 ON COMMIT DROP AS EXECUTE nd_fans(-11,100,0);
SELECT pg_temp.observe('Q13','[-13,-12]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q13));
CREATE TEMP TABLE capture_Q13P1 ON COMMIT DROP AS EXECUTE nd_fans(-11,1,0);
SELECT pg_temp.observe('Q13P1','[-13]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q13P1));
CREATE TEMP TABLE capture_Q13P2 ON COMMIT DROP AS EXECUTE nd_fans(-11,1,1);
SELECT pg_temp.observe('Q13P2','[-12]'::jsonb,(SELECT COALESCE(jsonb_agg(id ORDER BY ctid),'[]'::jsonb) FROM capture_Q13P2));
SELECT pg_temp.observe('Q14S','["bigint","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_activity'));
CREATE TEMP TABLE capture_Q14 ON COMMIT DROP AS EXECUTE nd_activity(-12,100,0);
SELECT pg_temp.observe('Q14','[[-11,-22,"rating",null],[-11,-21,"review",-52],[-11,-21,"review",-51],[-13,-21,"rating",null],[-11,-21,"rating",null]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(actor_id,movie_id,activity_type,review_id) ORDER BY ctid),'[]'::jsonb) FROM capture_Q14));
CREATE TEMP TABLE capture_Q14P1 ON COMMIT DROP AS EXECUTE nd_activity(-12,1,0);
SELECT pg_temp.observe('Q14P1','[[-11,-22,"rating",null]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(actor_id,movie_id,activity_type,review_id) ORDER BY ctid),'[]'::jsonb) FROM capture_Q14P1));
CREATE TEMP TABLE capture_Q14P2 ON COMMIT DROP AS EXECUTE nd_activity(-12,1,1);
SELECT pg_temp.observe('Q14P2','[[-11,-21,"review",-52]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(actor_id,movie_id,activity_type,review_id) ORDER BY ctid),'[]'::jsonb) FROM capture_Q14P2));
SELECT pg_temp.observe('Q15S','["bigint","integer","integer"]'::jsonb,(SELECT to_jsonb(parameter_types::text[]) FROM pg_prepared_statements WHERE name='nd_external'));
CREATE TEMP TABLE capture_Q15 ON COMMIT DROP AS EXECUTE nd_external(-21,100,0);
SELECT pg_temp.observe('Q15','[[-62,"external-b"],[-61,"external-a"]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,content) ORDER BY ctid),'[]'::jsonb) FROM capture_Q15));
CREATE TEMP TABLE capture_Q15P1 ON COMMIT DROP AS EXECUTE nd_external(-21,1,0);
SELECT pg_temp.observe('Q15P1','[[-62,"external-b"]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,content) ORDER BY ctid),'[]'::jsonb) FROM capture_Q15P1));
CREATE TEMP TABLE capture_Q15P2 ON COMMIT DROP AS EXECUTE nd_external(-21,1,1);
SELECT pg_temp.observe('Q15P2','[[-61,"external-a"]]'::jsonb,(SELECT COALESCE(jsonb_agg(jsonb_build_array(id,content) ORDER BY ctid),'[]'::jsonb) FROM capture_Q15P2));
\echo PLANS
\echo PLAN nd_search('ndv%_1211',10,0)
EXPLAIN (COSTS OFF) EXECUTE nd_search('ndv%_1211',10,0);
\echo PLAN nd_tag(-41,10,0)
EXPLAIN (COSTS OFF) EXECUTE nd_tag(-41,10,0);
\echo PLAN nd_ranking(10,0)
EXPLAIN (COSTS OFF) EXECUTE nd_ranking(10,0);
\echo PLAN nd_reviews(-21,10,0)
EXPLAIN (COSTS OFF) EXECUTE nd_reviews(-21,10,0);
\echo PLAN nd_activity(-12,10,0)
EXPLAIN (COSTS OFF) EXECUTE nd_activity(-12,10,0);
\echo CASCADES
INSERT INTO review_likes(review_id,user_id) VALUES(-51,-12),(-51,-13);
SELECT pg_temp.observe('V06','2'::jsonb,(SELECT to_jsonb(like_count) FROM v_review_like_counts WHERE review_id=-51));
SAVEPOINT delete_case;
DELETE FROM reviews WHERE id=-51;
SELECT pg_temp.observe('D01','[0,1]'::jsonb,(SELECT jsonb_build_array((SELECT count(*) FROM review_likes WHERE review_id=-51), (SELECT count(*) FROM reviews WHERE id=-52))));
ROLLBACK TO delete_case;
SAVEPOINT delete_case;
DELETE FROM lists WHERE id=-71;
SELECT pg_temp.observe('D02','[0,2]'::jsonb,(SELECT jsonb_build_array((SELECT count(*) FROM list_items WHERE list_id=-71), (SELECT count(*) FROM movies WHERE id IN (-21,-22)))));
ROLLBACK TO delete_case;
SAVEPOINT delete_case;
DELETE FROM movies WHERE id=-21;
SELECT pg_temp.observe('D03','[0,0,0,0,0,0,0,0,0,1,1,1]'::jsonb,(SELECT jsonb_build_array((SELECT count(*) FROM movie_credits WHERE movie_id=-21), (SELECT count(*) FROM movie_tags WHERE movie_id=-21), (SELECT count(*) FROM source_movie_stats WHERE movie_id=-21), (SELECT count(*) FROM external_reviews WHERE movie_id=-21), (SELECT count(*) FROM ratings WHERE movie_id=-21), (SELECT count(*) FROM reviews WHERE movie_id=-21), (SELECT count(*) FROM user_movie_status WHERE movie_id=-21), (SELECT count(*) FROM list_items WHERE movie_id=-21), (SELECT count(*) FROM review_likes WHERE review_id=-51), (SELECT count(*) FROM lists WHERE id=-71), (SELECT count(*) FROM people WHERE id=-31), (SELECT count(*) FROM tags WHERE id=-41))));
ROLLBACK TO delete_case;
SAVEPOINT delete_case;
INSERT INTO follows(follower_id,followee_id) VALUES(-11,-12);
INSERT INTO reviews(id,user_id,movie_id,content) OVERRIDING SYSTEM VALUE VALUES(-53,-12,-21,'other');
INSERT INTO review_likes(review_id,user_id) VALUES(-53,-11);
DELETE FROM users WHERE id=-11;
SELECT pg_temp.observe('D04','[0,0,0,0,0,0,0,0,1,1]'::jsonb,(SELECT jsonb_build_array((SELECT count(*) FROM ratings WHERE user_id=-11), (SELECT count(*) FROM reviews WHERE user_id=-11), (SELECT count(*) FROM user_movie_status WHERE user_id=-11), (SELECT count(*) FROM lists WHERE user_id=-11), (SELECT count(*) FROM review_likes WHERE user_id=-11), (SELECT count(*) FROM review_likes WHERE review_id=-51), (SELECT count(*) FROM list_items WHERE list_id=-71), (SELECT count(*) FROM follows WHERE follower_id=-11 OR followee_id=-11), (SELECT count(*) FROM users WHERE id=-12), (SELECT count(*) FROM movies WHERE id=-21))));
ROLLBACK TO delete_case;
ROLLBACK;
\echo CLEANUP
SELECT json_build_object('fixture_users',(SELECT count(*) FROM users WHERE id BETWEEN -15 AND -11),'fixture_movies',(SELECT count(*) FROM movies WHERE id BETWEEN -24 AND -21));
