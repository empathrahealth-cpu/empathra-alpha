import unittest
from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch
import pipeline

TODAY = date(2026, 12, 16)
def row(**changes):
    base = {"practice_name":"Practice A","email":"owner@practice.example",
            "contact_name":"Practice team", "business_phone":"555-0100",
            "website":"https://www.practice.example/", "county":"Hall", "approved":True,
            "suppressed":False,"stage":None,"sent_at":datetime(2026,12,14,17,tzinfo=timezone.utc)}
    base.update(changes)
    return base

def fields(**changes):
    result = {"email":"owner@practice.example","stage":"contacted","owner_name":"Owner",
              "linkedin_url":"https://www.linkedin.com/in/owner","next_action":"call",
              "next_due":"2026-12-17","demo_date":""}
    result.update(changes)
    return result

class PipelineTests(unittest.TestCase):
    def test_initial_step_is_day_three(self):
        self.assertEqual(pipeline.suggested_stage(row()),"contacted")
        self.assertEqual(pipeline.next_step(row()),("linkedin",TODAY))

    def test_suppressed_and_reply_not_queued(self):
        for values in ({"suppressed":True},{"suppression_reason":"reply"},{"failed_at":True},{"replied_at":True}):
            lead = row(**values)
            self.assertEqual(pipeline.next_step(lead),("none",None))
            self.assertEqual(pipeline.call_shortlist([lead],TODAY),[])
        self.assertEqual(pipeline.suggested_stage(row(suppression_reason="reply")),"responded")

    def test_saved_task_respected(self):
        lead = row(stage="contacted", next_action="call", next_due=TODAY)
        self.assertEqual(pipeline.next_step(lead),("call",TODAY))
        self.assertEqual(pipeline.call_shortlist([lead],TODAY),[lead])
        self.assertEqual(pipeline.call_shortlist([row(stage="contacted",next_action="call",next_due=date(2026,12,20))],TODAY),[])

    def test_funnel_counts_distinct_practice_domains(self):
        data=[row(),row(email="other@practice.example",website="https://practice.example/team",stage="active")]
        self.assertEqual(pipeline.counts(data),{"contacted":1,"responded":1,"demos":1,"accepted":1,"active":1})

    def test_validates_link_and_demo(self):
        self.assertEqual(pipeline.validate(fields())[5],date(2026,12,17))
        for value in ("javascript:alert(1)","https://linkedin.com.evil.com/in/owner","https://linkedin.com@other.example/in/owner"):
            with self.assertRaises(ValueError):
                pipeline.validate(fields(linkedin_url=value))
        with self.assertRaises(ValueError):
            pipeline.validate(fields(stage="demo_booked"))
        with self.assertRaises(ValueError):
            pipeline.validate(fields(next_due=""))
        self.assertEqual(pipeline.validate(fields(stage="active"))[4:6],("none",None))

    def test_escaped_render(self):
        html=pipeline.render_pipeline([row(practice_name='<script>bad</script>')],lambda *a:"token",TODAY)
        self.assertIn("&lt;script&gt;",html)
        self.assertNotIn("<script>",html)
        self.assertIn("Save progress",html)
        self.assertIn("Follow-up &amp; daily call list",html)

    @patch("pipeline.connection")
    def test_save_no_sends_and_suppression_clears_task(self, connection):
        conn=connection.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value={"suppressed":True}
        self.assertIn("No email was sent",pipeline.save(fields()))
        args=conn.execute.call_args.args[1]
        self.assertEqual(args[4:6],("none",None))
        self.assertEqual(conn.execute.call_count,2)
        self.assertTrue(all("activity" not in call.args[0].split("INSERT INTO")[-1] for call in conn.execute.call_args_list[1:]))

    @patch("pipeline.connection")
    def test_missing_prospect_rejected(self,connection):
        conn=connection.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value=None
        with self.assertRaises(ValueError):
            pipeline.save(fields())
        self.assertEqual(conn.execute.call_count,1)

if __name__ == "__main__":
    unittest.main()
