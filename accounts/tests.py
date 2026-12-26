from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from .models import User


class UserModelTests(TestCase):
    def test_active_user_model_is_accounts_user(self):
        self.assertIs(get_user_model(), User)

    def test_dentist_saved_with_role(self):
        dentist = User.objects.create_user(
            username="dr_test",
            password="test-password-123!",
            role=User.Role.DENTIST,
        )
        dentist.refresh_from_db()
        self.assertEqual(dentist.role, User.Role.DENTIST)

    def test_superuser_has_empty_role(self):
        admin = User.objects.create_superuser(
            username="admin_test",
            email="admin@example.test",
            password="test-password-123!",
        )
        admin.refresh_from_db()
        self.assertEqual(admin.role, "")

    def test_unknown_role_rejected_by_full_clean(self):
        user = User(
            username="bad_role",
            password="test-password-123!",
            role="RECEPTIONIST",
        )
        with self.assertRaises(ValidationError) as ctx:
            user.full_clean()
        self.assertIn("role", ctx.exception.message_dict)
