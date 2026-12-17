import json
import unittest
from datetime import date
from unittest.mock import patch
import partner_pipeline as pp

def row(**changes):
    fields=("partner_id","organization","category","priority","contact","contact_url","source_url","reach","relationships","angle")
    r=dict(zip(fields,json.loads(pp.SEED.read_text())[0]))
    r.update(stage="research",next_due=None,notes="")
    r.update(changes)
    return r

class PartnershipTests(unittest.TestCase):
    def test_seed_twenty_unique_and_public_sources(self):
        rows=json.loads(pp.SEED.read_text())
        self.assertEqual(len(rows),20)
        self.assertEqual(len(set(r[0] for r in rows)),20)
        for r in rows:
            self.assertEqual(len(r),10)
            self.assertIn(r[2],pp.KINDS)
            pp.https_url(r[5]); pp.https_url(r[6])

    def test_render_and_escape(self):
        out=pp.render([row(organization="<script>test</script>")],lambda *args:"token")
        self.assertNotIn("<script>",out)
        self.assertIn("&lt;script&gt;test",out)
        self.assertIn('action="/review/partner"',out)
        self.assertIn("All outreach is manual",out)
        self.assertIn("Founder outreach draft",out)

    def test_draft_is_manual_and_technology_does_not_claim_integration(self):
        text=pp.draft(row(category="Technology",partner_id="jane"))
        self.assertIn("before any integration commitment",text)
        self.assertNotIn("five placements",text)
        self.assertIn("five placements",pp.draft(row()))

    @patch("partner_pipeline.connection")
    def test_save_and_clear_closed_date(self,connection):
        conn=connection.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value={"partner_id":"test"}
        result=pp.save(dict(partner_id="test",stage="closed",next_due="2027-01-01",contact="Team",notes="Stopped"))
        self.assertIn("No outreach sent",result)
        self.assertEqual(conn.execute.call_args.args[1][1],None)

    def test_validation(self):
        for url in ("javascript:alert(1)","https://abc@evil.example","http://example.com"):
            with self.assertRaises(ValueError): pp.https_url(url)
        with self.assertRaises(ValueError): pp.save(dict(partner_id="test",stage="pretend"))
        with self.assertRaises(ValueError): pp.save(dict(partner_id="test",stage="research",next_due="bad"))
    
    @patch("partner_pipeline.connection")
    def test_add_duplicate(self,connection):
        conn=connection.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value={"partner_id":"test"}
        fields=dict(organization="Existing",category="GPO",contact="Team",contact_url="https://example.com/contact",source_url="https://example.com",angle="Ask",reach="Unknown")
        with self.assertRaises(ValueError): pp.add(fields)
        self.assertEqual(conn.execute.call_count,1)
    
    @patch("partner_pipeline.connection")
    def test_add_creates_research_record(self,connection):
        conn=connection.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value=None
        fields=dict(organization="New",category="GPO",contact="Team",contact_url="https://example.com/contact",source_url="https://example.com",angle="Ask",reach="Unknown")
        self.assertIn("No outreach sent",pp.add(fields))
        self.assertEqual(conn.execute.call_count,2)

if __name__=="__main__": unittest.main()
