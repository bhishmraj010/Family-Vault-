# Generated for the Sage track — Persona Chat initial migration

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('accounts', '0004_familyrelationship'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AIPersona',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('persona_name', models.CharField(max_length=255)),
                ('base_prompt', models.TextField(blank=True)),
                ('voice_model_id', models.CharField(blank=True, max_length=255)),
                ('avatar_model_id', models.CharField(blank=True, max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('subject_member', models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='ai_persona',
                    to='accounts.familymember',
                )),
            ],
            options={
                'verbose_name': 'AI Persona',
                'verbose_name_plural': 'AI Personas',
            },
        ),
        migrations.CreateModel(
            name='ChatSession',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('mode', models.CharField(
                    choices=[('text', 'Text Chat'), ('voice', 'Voice Chat'), ('video', 'Video Chat')],
                    default='text',
                    max_length=10,
                )),
                ('ai_disclaimer_shown', models.BooleanField(default=False)),
                ('is_child_mode', models.BooleanField(default=False)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('family', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='chat_sessions',
                    to='accounts.family',
                )),
                ('subject_member', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='chat_sessions_as_subject',
                    to='accounts.familymember',
                )),
                ('participant', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='chat_sessions',
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={
                'ordering': ['-created_at'],
                'indexes': [
                    models.Index(fields=['family', 'participant'], name='persona_cha_family_part_idx'),
                    models.Index(fields=['subject_member', 'is_active'], name='persona_cha_subject_active_idx'),
                ],
            },
        ),
        migrations.CreateModel(
            name='ChatMessage',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('role', models.CharField(
                    choices=[('user', 'User'), ('assistant', 'Assistant (AI Persona)'), ('system', 'System')],
                    max_length=10,
                )),
                ('content', models.TextField()),
                ('tone_label', models.CharField(
                    blank=True,
                    choices=[
                        ('neutral', 'Neutral'),
                        ('happy', 'Happy / Celebratory'),
                        ('sad', 'Sad / Grieving'),
                        ('nostalgic', 'Nostalgic / Reflective'),
                        ('curious', 'Curious / Inquisitive'),
                        ('anxious', 'Anxious / Worried'),
                        ('distressed', 'Distressed / Crisis'),
                        ('child_safe', 'Child-safe simplified'),
                    ],
                    default='neutral',
                    max_length=20,
                )),
                ('is_distress_flagged', models.BooleanField(default=False)),
                ('distress_resources_shown', models.BooleanField(default=False)),
                ('is_child_safe_mode', models.BooleanField(default=False)),
                ('source_memory_ids', models.JSONField(blank=True, default=list)),
                ('recreation_label_shown', models.BooleanField(default=False)),
                ('audio_url', models.URLField(blank=True)),
                ('video_url', models.URLField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('session', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='messages',
                    to='persona_chat.chatsession',
                )),
            ],
            options={
                'ordering': ['created_at'],
                'indexes': [
                    models.Index(fields=['session', 'role'], name='persona_cha_session_role_idx'),
                    models.Index(fields=['is_distress_flagged'], name='persona_cha_distress_idx'),
                ],
            },
        ),
    ]
