from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.db import DatabaseError
from django.test import TestCase, override_settings

from generic_notifications import send_notification, send_notifications
from generic_notifications.channels import EmailChannel, WebsiteChannel
from generic_notifications.frequencies import RealtimeFrequency
from generic_notifications.models import Notification, NotificationChannel
from generic_notifications.registry import registry
from generic_notifications.types import NotificationType
from generic_notifications.utils import get_notifications, get_unread_count, mark_notifications_as_read

from .test_helpers import create_notification_with_channels

User = get_user_model()


class TestNotificationType(NotificationType):
    key = "test_type"
    name = "Test Type"
    description = ""
    default_frequency = RealtimeFrequency


class OtherNotificationType(NotificationType):
    key = "other_type"
    name = "Other Type"
    description = ""


class GroupingNotificationType(NotificationType):
    key = "grouping_type"
    name = "Grouping Type"
    description = "Notification that supports grouping"

    @classmethod
    def should_save(cls, notification):
        # Look for existing unread notification with same actor and target
        existing = Notification.objects.filter(
            recipient=notification.recipient,
            notification_type=notification.notification_type,
            actor=notification.actor,
            content_type_id=notification.content_type_id,
            object_id=notification.object_id,
            read__isnull=True,
        ).first()

        if existing:
            # Update count in metadata
            count = existing.metadata.get("count", 1)
            existing.metadata["count"] = count + 1
            existing.save()
            return False

        return True


class SendNotificationTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="test", email="test@example.com", password="testpass")
        self.actor = User.objects.create_user(username="actor", email="actor@example.com", password="testpass")

        # Register test notification type
        self.notification_type = TestNotificationType
        registry.register_type(TestNotificationType)

    def tearDown(self):
        mail.outbox.clear()

    @override_settings(DEFAULT_FROM_EMAIL="test@example.com")
    def test_send_notification_basic(self):
        notification = send_notification(
            recipient=self.user,
            notification_type=self.notification_type,
            subject="Test Subject",
            text="Test message",
        )

        self.assertIsInstance(notification, Notification)
        assert notification is not None
        self.assertEqual(notification.recipient, self.user)
        self.assertEqual(notification.notification_type, "test_type")
        self.assertEqual(notification.subject, "Test Subject")
        self.assertEqual(notification.text, "Test message")
        self.assertIsNone(notification.actor)
        self.assertIsNone(notification.target)

        # Verify both channels were created
        channels = NotificationChannel.objects.filter(notification=notification)
        self.assertEqual(channels.count(), 2)
        channel_names = [c.channel for c in channels]
        self.assertIn("website", channel_names)
        self.assertIn("email", channel_names)

        # Verify email was sent
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, [self.user.email])
        self.assertIn("Test Subject", email.subject)

    def test_send_notification_with_actor_and_target(self):
        notification = send_notification(
            recipient=self.user,
            notification_type=self.notification_type,
            actor=self.actor,
            target=self.actor,  # Using actor as target for simplicity
            url="/test/url",
            metadata={"key": "value"},
        )

        assert notification is not None
        self.assertEqual(notification.actor, self.actor)
        self.assertEqual(notification.target, self.actor)
        self.assertEqual(notification.url, "/test/url")
        self.assertEqual(notification.metadata, {"key": "value"})

    def test_send_notification_invalid_type(self):
        class InvalidNotificationType(NotificationType):
            key = "invalid_type"
            name = "Invalid Type"
            description = ""

        invalid_type = InvalidNotificationType
        with self.assertRaises(ValueError) as cm:
            send_notification(recipient=self.user, notification_type=invalid_type)

        self.assertIn("not registered", str(cm.exception))

    @override_settings(DEFAULT_FROM_EMAIL="test@example.com")
    def test_send_notification_with_disabled_channel(self):
        # Disable website channel for this user
        self.notification_type.disable_channel(self.user, WebsiteChannel)

        notification = send_notification(
            recipient=self.user,
            notification_type=self.notification_type,
            subject="Test Subject",
            text="Test message",
        )

        # Notification should only have email channel
        assert notification is not None
        channel_keys = notification.get_channels()
        self.assertNotIn("website", channel_keys)
        self.assertIn("email", channel_keys)
        self.assertEqual(len(channel_keys), 1)

        # Verify email was sent
        self.assertEqual(len(mail.outbox), 1)

    def test_send_notification_with_all_channels_disabled(self):
        # Disable both channels for this user
        self.notification_type.disable_channel(self.user, WebsiteChannel)
        self.notification_type.disable_channel(self.user, EmailChannel)

        notification = send_notification(recipient=self.user, notification_type=self.notification_type)

        # Should return None when no channels are enabled
        self.assertIsNone(notification)

    def test_send_notification_with_forbidden_channels(self):
        # Create a notification type with forbidden channels
        class ForbiddenTestType(NotificationType):
            key = "forbidden_test"
            name = "Forbidden Test"
            forbidden_channels = [WebsiteChannel]

        registry.register_type(ForbiddenTestType)

        notification = send_notification(recipient=self.user, notification_type=ForbiddenTestType)

        # Should only have email channel (website is forbidden)
        self.assertIsNotNone(notification)
        assert notification is not None
        channel_keys = notification.get_channels()
        self.assertNotIn("website", channel_keys)
        self.assertIn("email", channel_keys)
        self.assertEqual(len(channel_keys), 1)

    def test_send_notification_without_email_no_mail_sent(self):
        """Test that no email is sent when recipient has no email address"""
        # Create user without email
        user_no_email = User.objects.create_user(username="nomail", password="testpass")
        user_no_email.email = ""
        user_no_email.save()

        # Send notification
        notification = send_notification(
            recipient=user_no_email,
            notification_type=self.notification_type,
            subject="Test Subject",
            text="Test message",
        )

        # Verify notification was created
        self.assertIsNotNone(notification)

        # Verify only website channel was created (not email)
        channels = NotificationChannel.objects.filter(notification=notification)
        self.assertEqual(channels.count(), 1)
        self.assertEqual(channels.first().channel, "website")

        # Verify no email was sent
        self.assertEqual(len(mail.outbox), 0)


class SendNotificationsTest(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(username="test1", email="test1@example.com", password="testpass")
        self.user2 = User.objects.create_user(username="test2", email="test2@example.com", password="testpass")
        self.actor = User.objects.create_user(username="actor", email="actor@example.com", password="testpass")
        self.recipients = [self.user1, self.user2]

        # Register test notification type
        self.notification_type = TestNotificationType
        registry.register_type(TestNotificationType)

    def tearDown(self):
        mail.outbox.clear()

    @override_settings(DEFAULT_FROM_EMAIL="test@example.com")
    def test_send_notifications_basic(self):
        notification_count = send_notifications(
            recipients=self.recipients,
            notification_type=self.notification_type,
            subject="Test Subject",
            text="Test message",
        )

        # Verify both notifications were created
        self.assertEqual(notification_count, 2)

        notifications = Notification.objects.filter(
            recipient__in=self.recipients,
            notification_type=self.notification_type.key,
            subject="Test Subject",
            text="Test message",
            actor=None,
        )
        self.assertEqual(notifications.count(), 2)
        self.assertIsNone(notifications[0].target)
        self.assertIsNone(notifications[1].target)

        # Verify both channels were created for each notification
        channels = NotificationChannel.objects.filter(notification=notifications[0])
        self.assertEqual(channels.count(), 2)
        channel_names = [c.channel for c in channels]
        self.assertIn("website", channel_names)
        self.assertIn("email", channel_names)
        channels = NotificationChannel.objects.filter(notification=notifications[1])
        self.assertEqual(channels.count(), 2)
        channel_names = [c.channel for c in channels]
        self.assertIn("website", channel_names)
        self.assertIn("email", channel_names)

        # Verify emails were sent
        self.assertEqual(len(mail.outbox), 2)
        email = mail.outbox[0]
        self.assertEqual(email.to, [self.user1.email])
        self.assertIn("Test Subject", email.subject)
        email = mail.outbox[1]
        self.assertEqual(email.to, [self.user2.email])
        self.assertIn("Test Subject", email.subject)

    def test_send_notifications_with_actor_and_target(self):
        url = "/test/url"
        metadata = {"key": "value"}
        notification_count = send_notifications(
            recipients=self.recipients,
            notification_type=self.notification_type,
            actor=self.actor,
            target=self.actor,  # Using actor as target for simplicity
            url=url,
            metadata=metadata,
        )

        # Verify both notifications were created
        self.assertEqual(notification_count, 2)

        notifications = Notification.objects.filter(
            recipient__in=self.recipients,
            notification_type=self.notification_type.key,
            actor=self.actor,
            url=url,
            metadata=metadata,
        )
        self.assertEqual(notifications.count(), 2)
        self.assertEqual(notifications[0].target, self.actor)
        self.assertEqual(notifications[1].target, self.actor)

    def test_send_notifications_invalid_type(self):
        class InvalidNotificationType(NotificationType):
            key = "invalid_type"
            name = "Invalid Type"
            description = ""

        invalid_type = InvalidNotificationType
        with self.assertRaises(ValueError) as cm:
            send_notifications(recipients=self.recipients, notification_type=invalid_type)

        self.assertIn("not registered", str(cm.exception))

    @override_settings(DEFAULT_FROM_EMAIL="test@example.com")
    def test_send_notifications_with_disabled_channel(self):
        subject = "Test Subject"
        text = "Test message"

        # Disable website channel for one user
        self.notification_type.disable_channel(self.user1, WebsiteChannel)

        notification_count = send_notifications(
            recipients=self.recipients,
            notification_type=self.notification_type,
            subject=subject,
            text=text,
        )

        # Verify both notifications were created
        self.assertEqual(notification_count, 2)

        notifications = Notification.objects.filter(
            recipient__in=self.recipients,
            notification_type=self.notification_type.key,
            subject=subject,
            text=text,
        )
        self.assertEqual(notifications.count(), 2)

        # Notification should only have email channel for user1
        notification = notifications.get(recipient=self.user1)
        channel_keys = notification.get_channels()
        self.assertNotIn("website", channel_keys)
        self.assertIn("email", channel_keys)
        self.assertEqual(len(channel_keys), 1)

        # Notification should both channels for user2
        notification = notifications.get(recipient=self.user2)
        channel_keys = notification.get_channels()
        self.assertIn("website", channel_keys)
        self.assertIn("email", channel_keys)
        self.assertEqual(len(channel_keys), 2)

        # Verify emails was sent
        self.assertEqual(len(mail.outbox), 2)

    def test_send_notifications_with_all_channels_disabled(self):
        # Disable both channels for user1
        self.notification_type.disable_channel(self.user1, WebsiteChannel)
        self.notification_type.disable_channel(self.user1, EmailChannel)

        notification_count = send_notifications(
            recipients=self.recipients,
            notification_type=self.notification_type,
        )

        # Verify only one notification was created
        self.assertEqual(notification_count, 1)

        notifications = Notification.objects.filter(
            recipient__in=self.recipients,
            notification_type=self.notification_type.key,
        )
        self.assertEqual(notifications.count(), 1)

    def test_send_notifications_with_forbidden_channels(self):
        # Create a notification type with forbidden channels
        class ForbiddenTestType(NotificationType):
            key = "forbidden_test"
            name = "Forbidden Test"
            forbidden_channels = [WebsiteChannel]

        registry.register_type(ForbiddenTestType)

        notification_count = send_notifications(
            recipients=self.recipients,
            notification_type=ForbiddenTestType,
        )

        # Verify both notifications were created
        self.assertEqual(notification_count, 2)

        notifications = Notification.objects.filter(
            recipient__in=self.recipients,
            notification_type=ForbiddenTestType.key,
        )
        self.assertEqual(notifications.count(), 2)

        # All notifications should only have email channel (website is forbidden)
        for notification in notifications:
            channel_keys = notification.get_channels()
            self.assertNotIn("website", channel_keys)
            self.assertIn("email", channel_keys)
            self.assertEqual(len(channel_keys), 1)

    def test_send_notifications_without_email_no_mail_sent(self):
        """Test that no email is sent when recipient has no email address"""
        # Create user without email
        user_no_email = User.objects.create_user(username="nomail", password="testpass")
        user_no_email.email = ""
        user_no_email.save()

        subject = "Test Subject"
        text = "Test message"
        recipients = [user_no_email, self.user1]

        # Send notifications
        notification_count = send_notifications(
            recipients=recipients,
            notification_type=self.notification_type,
            subject=subject,
            text=text,
        )

        # Verify both notifications were created
        self.assertEqual(notification_count, 2)

        notifications = Notification.objects.filter(
            recipient__in=recipients,
            notification_type=self.notification_type.key,
            subject=subject,
            text=text,
        )
        self.assertEqual(notifications.count(), 2)

        # user_no_email should only have website channel
        channel_keys = notifications.get(recipient=user_no_email).get_channels()
        self.assertNotIn("email", channel_keys)
        self.assertIn("website", channel_keys)
        self.assertEqual(len(channel_keys), 1)
        # user1 should have both channels
        channel_keys = notifications.get(recipient=self.user1).get_channels()
        self.assertIn("website", channel_keys)
        self.assertIn("email", channel_keys)
        self.assertEqual(len(channel_keys), 2)

        # Verify only one email was sent
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, [self.user1.email])
        self.assertIn("Test Subject", email.subject)


class MarkNotificationsAsReadTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="test", email="test@example.com", password="testpass")
        registry.register_type(TestNotificationType)

        # Create test notifications
        self.notification1 = Notification.objects.create(
            recipient=self.user, notification_type="test_type", subject="First"
        )
        self.notification2 = Notification.objects.create(
            recipient=self.user, notification_type="test_type", subject="Second"
        )
        self.notification3 = Notification.objects.create(
            recipient=self.user, notification_type="test_type", subject="Third"
        )

    def test_mark_all_notifications_as_read(self):
        # All should be unread initially
        self.assertFalse(self.notification1.is_read)
        self.assertFalse(self.notification2.is_read)
        self.assertFalse(self.notification3.is_read)

        mark_notifications_as_read(self.user)

        # Refresh from database
        self.notification1.refresh_from_db()
        self.notification2.refresh_from_db()
        self.notification3.refresh_from_db()

        # All should now be read
        self.assertTrue(self.notification1.is_read)
        self.assertTrue(self.notification2.is_read)
        self.assertTrue(self.notification3.is_read)

    def test_mark_specific_notifications_as_read(self):
        notification_ids = [self.notification1.id, self.notification3.id]

        mark_notifications_as_read(self.user, notification_ids)

        # Refresh from database
        self.notification1.refresh_from_db()
        self.notification2.refresh_from_db()
        self.notification3.refresh_from_db()

        # Only specified notifications should be read
        self.assertTrue(self.notification1.is_read)
        self.assertFalse(self.notification2.is_read)
        self.assertTrue(self.notification3.is_read)

    def test_mark_already_read_notifications(self):
        # Mark one as read first
        self.notification1.mark_as_read()
        original_read_time = self.notification1.read

        mark_notifications_as_read(self.user)

        self.notification1.refresh_from_db()
        # Read time should not change for already read notifications
        self.assertEqual(self.notification1.read, original_read_time)

    def test_mark_notifications_other_user_not_affected(self):
        other_user = User.objects.create_user(username="other", email="other@example.com", password="testpass")
        other_notification = create_notification_with_channels(
            user=other_user,
            notification_type="test_type",
        )

        mark_notifications_as_read(self.user)

        other_notification.refresh_from_db()
        # Other user's notifications should not be affected
        self.assertFalse(other_notification.is_read)


class GetUnreadCountTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="test", email="test@example.com", password="testpass")
        registry.register_type(TestNotificationType)

    def test_get_unread_count_empty(self):
        count = get_unread_count(self.user, channel=WebsiteChannel)
        self.assertEqual(count, 0)

    def test_get_unread_count_with_unread_notifications(self):
        # Create unread notifications
        create_notification_with_channels(user=self.user, notification_type="test_type")
        create_notification_with_channels(user=self.user, notification_type="test_type")
        create_notification_with_channels(user=self.user, notification_type="test_type")

        count = get_unread_count(self.user, channel=WebsiteChannel)
        self.assertEqual(count, 3)

    def test_get_unread_count_with_mix_of_read_unread(self):
        # Create mix of read and unread
        notification1 = create_notification_with_channels(user=self.user, notification_type="test_type")
        create_notification_with_channels(user=self.user, notification_type="test_type")
        notification3 = create_notification_with_channels(user=self.user, notification_type="test_type")

        # Mark some as read
        notification1.mark_as_read()
        notification3.mark_as_read()

        count = get_unread_count(self.user, channel=WebsiteChannel)
        self.assertEqual(count, 1)

    def test_get_unread_count_other_user_not_counted(self):
        other_user = User.objects.create_user(username="other", email="other@example.com", password="testpass")

        # Create notifications for both users
        create_notification_with_channels(user=self.user, notification_type="test_type")
        create_notification_with_channels(user=other_user, notification_type="test_type")

        count = get_unread_count(self.user, channel=WebsiteChannel)
        self.assertEqual(count, 1)


class GetNotificationsForUserTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="test", email="test@example.com", password="testpass")
        registry.register_type(TestNotificationType)
        registry.register_type(OtherNotificationType)

        # Create test notifications
        self.notification1 = create_notification_with_channels(
            user=self.user,
            notification_type="test_type",
            subject="Test 1",
        )
        self.notification2 = create_notification_with_channels(
            user=self.user,
            notification_type="other_type",
            subject="Other 1",
        )
        self.notification3 = create_notification_with_channels(
            user=self.user,
            notification_type="test_type",
            subject="Test 2",
        )

        # Mark one as read
        self.notification2.mark_as_read()

    def test_get_all_notifications(self):
        notifications = get_notifications(self.user, channel=WebsiteChannel)

        self.assertEqual(notifications.count(), 3)
        # Should be ordered by -added (newest first)
        self.assertEqual(list(notifications), [self.notification3, self.notification2, self.notification1])

    def test_get_unread_only(self):
        notifications = get_notifications(self.user, channel=WebsiteChannel, unread_only=True)

        self.assertEqual(notifications.count(), 2)
        # Should not include the read notification
        self.assertIn(self.notification1, notifications)
        self.assertNotIn(self.notification2, notifications)
        self.assertIn(self.notification3, notifications)

    def test_get_with_limit(self):
        notifications = get_notifications(self.user, channel=WebsiteChannel, limit=2)

        self.assertEqual(notifications.count(), 2)
        # Should get the first 2 (newest)
        self.assertEqual(list(notifications), [self.notification3, self.notification2])

    def test_get_notifications_other_user_not_included(self):
        other_user = User.objects.create_user(username="other", email="other@example.com", password="testpass")
        create_notification_with_channels(user=other_user, notification_type="test_type")

        notifications = get_notifications(self.user, channel=WebsiteChannel)

        self.assertEqual(notifications.count(), 3)  # Only this user's notifications


class NotificationGroupingTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="test", email="test@example.com", password="testpass")
        self.actor = User.objects.create_user(username="actor", email="actor@example.com", password="testpass")
        self.target = User.objects.create_user(username="target", email="target@example.com", password="testpass")

        # Register the grouping notification type
        registry.register_type(GroupingNotificationType)

    def test_should_save_grouping_behavior(self):
        # First notification should be created
        notification1 = send_notification(
            recipient=self.user,
            notification_type=GroupingNotificationType,
            actor=self.actor,
            target=self.target,
            text="First comment",
        )

        self.assertIsNotNone(notification1)

        # Second notification should be grouped
        notification2 = send_notification(
            recipient=self.user,
            notification_type=GroupingNotificationType,
            actor=self.actor,
            target=self.target,
            text="Second comment",
        )

        # No new notification created
        self.assertIsNone(notification2)

        # Original notification should be updated
        assert notification1 is not None
        notification1.refresh_from_db()
        self.assertEqual(notification1.metadata["count"], 2)

        # Still only one notification in database
        self.assertEqual(Notification.objects.filter(recipient=self.user, notification_type="grouping_type").count(), 1)

    def test_grouping_with_different_actors(self):
        actor2 = User.objects.create_user(username="actor2", email="actor2@example.com", password="testpass")

        # First notification
        notification1 = send_notification(
            recipient=self.user,
            notification_type=GroupingNotificationType,
            actor=self.actor,
            target=self.target,
        )

        # Different actor - should create new notification
        notification2 = send_notification(
            recipient=self.user,
            notification_type=GroupingNotificationType,
            actor=actor2,
            target=self.target,
        )

        self.assertIsNotNone(notification1)
        self.assertIsNotNone(notification2)
        assert notification1 is not None
        assert notification2 is not None
        self.assertNotEqual(notification1.id, notification2.id)
        self.assertEqual(Notification.objects.filter(recipient=self.user, notification_type="grouping_type").count(), 2)

    def test_grouping_with_different_targets(self):
        target2 = User.objects.create_user(username="target2", email="target2@example.com", password="testpass")

        # First notification
        notification1 = send_notification(
            recipient=self.user,
            notification_type=GroupingNotificationType,
            actor=self.actor,
            target=self.target,
        )

        # Different target - should create new notification
        notification2 = send_notification(
            recipient=self.user,
            notification_type=GroupingNotificationType,
            actor=self.actor,
            target=target2,
        )

        self.assertIsNotNone(notification1)
        self.assertIsNotNone(notification2)
        assert notification1 is not None
        assert notification2 is not None
        self.assertNotEqual(notification1.id, notification2.id)
        self.assertEqual(Notification.objects.filter(recipient=self.user, notification_type="grouping_type").count(), 2)

    def test_grouping_ignores_read_notifications(self):
        # First notification
        notification1 = send_notification(
            recipient=self.user,
            notification_type=GroupingNotificationType,
            actor=self.actor,
            target=self.target,
        )

        # Mark it as read
        assert notification1 is not None
        notification1.mark_as_read()

        # Second notification should create new one (not group with read notification)
        notification2 = send_notification(
            recipient=self.user,
            notification_type=GroupingNotificationType,
            actor=self.actor,
            target=self.target,
        )

        self.assertIsNotNone(notification1)
        self.assertIsNotNone(notification2)
        assert notification2 is not None
        self.assertNotEqual(notification1.id, notification2.id)

    def test_grouping_updates_metadata_multiple_times(self):
        # Create first notification
        notification1 = send_notification(
            recipient=self.user,
            notification_type=GroupingNotificationType,
            actor=self.actor,
            target=self.target,
        )

        # Send 3 more notifications
        for i in range(3):
            result = send_notification(
                recipient=self.user,
                notification_type=GroupingNotificationType,
                actor=self.actor,
                target=self.target,
            )
            self.assertIsNone(result)

        # Check count was incremented correctly
        assert notification1 is not None
        notification1.refresh_from_db()
        self.assertEqual(notification1.metadata["count"], 4)

    @patch("generic_notifications.types.NotificationType.should_save")
    def test_transaction_atomicity(self, mock_should_save):
        # Simulate should_save raising an exception
        mock_should_save.side_effect = DatabaseError("Database error")

        with self.assertRaises(DatabaseError):
            send_notification(
                recipient=self.user,
                notification_type=TestNotificationType,
                actor=self.actor,
                target=self.target,
            )

        # No notification should be created due to transaction rollback
        self.assertEqual(Notification.objects.filter(recipient=self.user).count(), 0)
