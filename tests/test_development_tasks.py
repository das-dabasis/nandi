"""Development task approval and recovery contracts."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from genie_assistant.development.tasks import DevelopmentTasks, development_task_prompt


class DevelopmentTaskTests(unittest.TestCase):
    def test_approved_queue_uses_priority_then_manual_order_after_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'genie.db'
            store = DevelopmentTasks(path)
            low = store.create(goal='Low', project_id='genie')
            first = store.create(goal='First high', project_id='genie')
            second = store.create(goal='Second high', project_id='genie')
            store.update(low, priority=1)
            store.update(first, priority=5)
            store.update(second, priority=5)
            for task_id in (low, first, second):
                store.transition(task_id, 'approve')
            store.move(second, -1)
            reopened = DevelopmentTasks(path)
            self.assertEqual(reopened.next_approved()['id'], second)
            session = reopened.start(second, 'Implement second')
            reopened.finish(second, session, result='Tests: queue test passed\nBlockers: none',
                            success=True, auto_verify=True)
            self.assertEqual(reopened.get(second)['status'], 'complete')
            self.assertEqual(reopened.next_approved()['id'], first)
            self.assertIn('queue test passed', reopened.get(second)['verified_results'])

    def test_queue_stops_on_failure_or_unverified_result(self):
        with TemporaryDirectory() as directory:
            store = DevelopmentTasks(Path(directory) / 'genie.db')
            first = store.create(goal='First', project_id='genie')
            second = store.create(goal='Second', project_id='genie')
            store.transition(first, 'approve')
            store.transition(second, 'approve')
            session = store.start(first, 'Run first')
            store.finish(first, session, result='Tests: failed', success=False, auto_verify=True)
            self.assertIsNone(store.next_approved())
            store.transition(first, 'cancel')
            self.assertEqual(store.next_approved()['id'], second)
            session = store.start(second, 'Run second')
            store.finish(second, session, result='Changes: done', success=True, auto_verify=True)
            self.assertEqual(store.get(second)['status'], 'needs_review')
            self.assertIsNone(store.next_approved())

    def test_success_with_placement_blocker_remains_visible_for_review(self):
        with TemporaryDirectory() as directory:
            store = DevelopmentTasks(Path(directory) / 'genie.db')
            task_id = store.create(goal='Move Bloodline to a sibling project', project_id='genie')
            store.transition(task_id, 'approve')
            session = store.start(task_id, 'Move Bloodline')
            store.finish(
                task_id, session,
                result='Tests: existing app tests passed\nBlockers: sibling project is outside write scope\n'
                       'Next step: Run relocation with sibling project write access',
                success=True, auto_verify=True,
            )
            task = store.get(task_id)
            self.assertEqual(task['status'], 'needs_review')
            self.assertEqual(task['blockers'], 'sibling project is outside write scope')
            self.assertEqual(task['verified_results'], '')
            self.assertEqual(store.sessions(task_id)[0]['blockers'], task['blockers'])

    def test_interrupted_run_blocks_pending_work_after_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'genie.db'
            store = DevelopmentTasks(path)
            first = store.create(goal='First', project_id='genie')
            second = store.create(goal='Second', project_id='genie')
            store.transition(first, 'approve')
            store.transition(second, 'approve')
            store.start(first, 'Run first')
            reopened = DevelopmentTasks(path)
            self.assertEqual(reopened.get(first)['status'], 'paused')
            self.assertIsNone(reopened.next_approved())
            reopened.transition(first, 'cancel')
            self.assertEqual(reopened.next_approved()['id'], second)

    def test_existing_task_database_gains_archive_and_title_columns(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'genie.db'
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE development_tasks (id TEXT PRIMARY KEY, position INTEGER, "
                           "status TEXT, next_step TEXT, necessity INTEGER)")
                db.commit()
            DevelopmentTasks(path)
            with closing(sqlite3.connect(path)) as db:
                columns = {row[1] for row in db.execute('PRAGMA table_info(development_tasks)')}
            self.assertIn('archived_at', columns)
            self.assertIn('title', columns)

    def test_rename_preserves_goal_identity_and_archive_title_after_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'genie.db'
            store = DevelopmentTasks(path)
            first = store.create(goal='Fix report dates', project_id='genie')
            second = store.create(goal='Fix report dates', project_id='genie')
            self.assertEqual(store.get(first)['title'], 'Fix report dates')
            with self.assertRaisesRegex(ValueError, 'cannot be empty'):
                store.rename(first, '  ')
            store.transition(first, 'approve')
            session = store.start(first, 'Original prompt')
            store.rename(first, 'UTC report correction')
            self.assertEqual(store.get(second)['title'], 'Fix report dates')
            store.finish(first, session, result='Tests: dates passed', success=True)
            store.transition(first, 'verify', verified_results='Date test passed')
            store.rename(first, 'Verified UTC report')
            store.transition(first, 'archive')
            reopened = DevelopmentTasks(path)
            archived = next(task for task in reopened.list(include_archived=True) if task['id'] == first)
            self.assertEqual(archived['title'], 'Verified UTC report')
            self.assertEqual(archived['goal'], 'Fix report dates')
            self.assertEqual(reopened.sessions(first)[0]['prompt'], 'Original prompt')
            with self.assertRaisesRegex(ValueError, 'archived'):
                reopened.rename(first, 'Hidden edit')
            reopened.transition(first, 'restore')
            self.assertEqual(reopened.get(first)['title'], 'Verified UTC report')

    def test_approved_prompt_routes_to_change_despite_conversation_history(self):
        from genie_assistant.development.coordinator import classify_development_request
        prompt = ('Implement this approved Development task in one bounded session. '
                  'Source conversation: open previous history')
        self.assertEqual(classify_development_request(prompt), 'change')

    def test_approved_prompt_keeps_new_app_in_selected_project(self):
        task = {
            'project_id': 'genie', 'goal': 'Create Bloodline as a standalone app',
            'criteria': 'App starts', 'source_conversation': 'Build a family history app',
        }
        prompt = development_task_prompt(task, None)
        self.assertIn('Selected Development project ID: genie', prompt)
        self.assertIn('do not nest it inside Genie', prompt)
        self.assertIn('report the placement blocker', prompt)
        self.assertIn('Goal: Create Bloodline as a standalone app', prompt)

    def test_intake_requires_approval_and_verified_completion(self):
        with TemporaryDirectory() as directory:
            store = DevelopmentTasks(Path(directory) / 'genie.db')
            task_id = store.create(goal='Fix report dates', project_id='genie',
                                   source_session_id='conversation-1',
                                   source_conversation='The dates shifted.', criteria='UTC dates pass tests')
            self.assertEqual(store.get(task_id)['status'], 'idea')
            self.assertFalse(store.list()[0]['eligible'])
            with self.assertRaises(ValueError):
                store.start(task_id, 'Implement')
            store.transition(task_id, 'approve')
            session = store.start(task_id, 'Implement UTC conversion')
            store.note(session, 'files_changed', 'report.py')
            store.note(session, 'validation', 'date tests passed')
            store.finish(task_id, session, result='Tests: date tests passed\nNext step: Check UTC output', success=True)
            self.assertEqual(store.get(task_id)['status'], 'needs_review')
            with self.assertRaises(ValueError):
                store.transition(task_id, 'verify')
            store.transition(task_id, 'verify', verified_results='UTC date test and diff checked')
            reopened = DevelopmentTasks(Path(directory) / 'genie.db')
            self.assertEqual(reopened.get(task_id)['status'], 'complete')
            self.assertIn('report.py', reopened.sessions(task_id)[0]['changes'])
            self.assertIn('date tests passed', reopened.sessions(task_id)[0]['tests'])
            self.assertEqual(reopened.sessions(task_id)[0]['next_step'], 'Check UTC output')

    def test_dependencies_resources_and_recovery(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'genie.db'
            store = DevelopmentTasks(path)
            first = store.create(goal='Foundation', project_id='genie')
            second = store.create(goal='Dependent', project_id='genie')
            store.update(second, dependencies=[first], estimated_tokens=500)
            store.transition(second, 'approve')
            self.assertFalse(store.list(available_tokens=100)[1]['eligible'])
            store.transition(first, 'approve')
            session = store.start(first, 'Build foundation')
            another = store.create(goal='Independent', project_id='genie')
            store.transition(another, 'approve')
            with self.assertRaisesRegex(ValueError, 'Another Development task'):
                store.start(another, 'Start while foundation runs')
            restarted = DevelopmentTasks(path)
            self.assertEqual(restarted.get(first)['status'], 'paused')
            self.assertEqual(restarted.sessions(first)[0]['status'], 'interrupted')
            self.assertFalse(restarted.list(available_tokens=1000)[1]['eligible'])
            restarted.transition(first, 'resume')
            session = restarted.start(first, 'Continue foundation')
            restarted.finish(first, session, result='Ready for review', success=True)
            restarted.transition(first, 'verify', verified_results='Tests pass')
            self.assertTrue(restarted.list(available_tokens=1000)[1]['eligible'])
            self.assertFalse(restarted.list(available_tokens=100)[1]['eligible'])

    def test_pause_wins_race_with_success_and_resume_uses_checkpoint(self):
        with TemporaryDirectory() as directory:
            store = DevelopmentTasks(Path(directory) / 'genie.db')
            task_id = store.create(goal='Repair dates', project_id='genie',
                                   source_conversation='Dates drifted', criteria='UTC test passes')
            store.transition(task_id, 'approve')
            session = store.start(task_id, 'First run')
            self.assertEqual(store.list()[0]['active_session']['id'], session)
            store.note(session, 'inspection', 'Read date parser')
            store.note(session, 'files_changed', 'Edited date parser')
            store.note(session, 'test_result', 'UTC test passed')
            store.transition(task_id, 'pause')
            store.finish(task_id, session, result='Next step: Verify DST edge case', success=True)
            self.assertEqual(store.get(task_id)['status'], 'paused')
            self.assertEqual(store.sessions(task_id)[0]['status'], 'interrupted')
            self.assertIsNone(store.list()[0]['active_session'])
            store.transition(task_id, 'resume')
            prompt = development_task_prompt(store.get(task_id), store.sessions(task_id)[0])
            for detail in ('UTC test passes', 'Dates drifted', 'Read date parser',
                           'Edited date parser', 'UTC test passed', 'Verify DST edge case'):
                self.assertIn(detail, prompt)

    def test_archive_hides_task_without_completing_it_and_restores_history(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'genie.db'
            store = DevelopmentTasks(path)
            first = store.create(goal='Foundation', project_id='genie')
            dependent = store.create(goal='Dependent', project_id='genie')
            store.update(dependent, dependencies=[first])
            store.transition(first, 'approve')
            session = store.start(first, 'Build foundation')
            with self.assertRaises(ValueError):
                store.transition(first, 'archive')
            store.transition(first, 'pause')
            with self.assertRaises(ValueError):
                store.transition(first, 'archive')
            store.finish(first, session, result='Needs verification', success=True)
            store.transition(first, 'resume')
            session = store.start(first, 'Complete foundation')
            store.finish(first, session, result='Needs verification', success=True)
            store.transition(first, 'archive')
            self.assertEqual([task['id'] for task in store.list()], [dependent])
            self.assertEqual(store.get(first)['status'], 'needs_review')
            self.assertEqual(store.sessions(first)[0]['result'], 'Needs verification')
            self.assertFalse(store.list(include_archived=True)[1]['eligible'])
            with self.assertRaises(ValueError):
                store.transition(first, 'verify', verified_results='Checked')
            reopened = DevelopmentTasks(path)
            self.assertTrue(reopened.get(first)['archived_at'])
            reopened.transition(first, 'restore')
            reopened.transition(first, 'verify', verified_results='Checked')
            self.assertEqual(reopened.get(first)['status'], 'complete')
            reopened.transition(first, 'archive')
            reopened.transition(dependent, 'approve')
            self.assertTrue(reopened.list()[0]['eligible'])

    def test_archived_approved_task_cannot_run_until_restored(self):
        with TemporaryDirectory() as directory:
            store = DevelopmentTasks(Path(directory) / 'genie.db')
            task_id = store.create(goal='Later work', project_id='genie')
            store.transition(task_id, 'approve')
            store.transition(task_id, 'archive')
            self.assertFalse(store.list(include_archived=True)[0]['eligible'])
            with self.assertRaises(ValueError):
                store.start(task_id, 'Do work')
            with self.assertRaises(ValueError):
                store.update(task_id, criteria='New criteria')
            store.transition(task_id, 'restore')
            self.assertTrue(store.list()[0]['eligible'])


if __name__ == '__main__':
    unittest.main()
