from django.db import models


class Scan(models.Model):
    domain = models.CharField(max_length=253)
    hosts = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.domain