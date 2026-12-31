from django.db import models

STATUSES = ("active", "archived")


class Tag(models.Model):
    user_id = models.PositiveIntegerField(db_index=True)
    name = models.CharField(max_length=100)
    color = models.CharField(max_length=32, default="#3b82f6")
    status = models.CharField(max_length=20, default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]
