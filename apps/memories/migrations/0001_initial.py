# Generated for the Sage track — Memory model initial migration

import apps.memories.models
import django.core.validators
import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('accounts', '0004_familyrelationship'),
        ('consent', '0005_consentrecord_expiry_reminder_sent'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Memory',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('title', models.CharField(max_length=255)),
                ('description', models.TextField(blank=True)),
                ('category', models.CharField(
                    choices=[
                        ('childhood', 'Childhood'),
                        ('wedding', 'Wedding'),
                        ('festival', 'Festival/Celebration'),
                        ('travel', 'Travel'),
                        ('family_gathering', 'Family Gathering'),
                        ('achievement', 'Achievement'),
                        ('daily_life', 'Daily Life'),
                        ('last_days', 'Final Days / Farewell'),
                        ('other', 'Other'),
                    ],
                    default='other',
                    max_length=30,
                )),
                ('memory_date', models.DateField(blank=True, null=True)),
                ('location', models.CharField(blank=True, max_length=255)),
                ('language', models.CharField(default='auto', max_length=20)),
                ('file', models.FileField(
                    upload_to=apps.memories.models.memory_file_path,
                    validators=[
                        django.core.validators.FileExtensionValidator(
                            allowed_extensions=[
                                'mp3', 'wav', 'm4a', 'ogg', 'flac', 'aac', 'opus', 'webm',
                                'mp4', 'mov', 'avi', 'mkv', 'm4v',
                                'jpg', 'jpeg', 'png', 'gif', 'heic', 'heif', 'webp', 'bmp',
                                'pdf', 'txt', 'doc', 'docx',
                            ]
                        ),
                        apps.memories.models.validate_file_size,
                    ],
                )),
                ('file_type', models.CharField(
                    choices=[('audio', 'Audio'), ('video', 'Video'), ('photo', 'Photo'), ('document', 'Document')],
                    max_length=10,
                )),
                ('file_size', models.PositiveBigIntegerField(default=0)),
                ('original_filename', models.CharField(blank=True, max_length=255)),
                ('transcription_status', models.CharField(
                    choices=[
                        ('not_applicable', 'Not Applicable'),
                        ('pending', 'Pending'),
                        ('in_progress', 'In Progress'),
                        ('completed', 'Completed'),
                        ('failed', 'Failed'),
                    ],
                    default='not_applicable',
                    max_length=20,
                )),
                ('transcript', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('family', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='memories',
                    to='accounts.family',
                )),
                ('subject_member', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='memories_as_subject',
                    to='accounts.familymember',
                )),
                ('uploaded_by', models.ForeignKey(
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='uploaded_memories',
                    to=settings.AUTH_USER_MODEL,
                )),
                ('consent_record', models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name='memories',
                    to='consent.consentrecord',
                )),
            ],
            options={
                'ordering': ['-created_at'],
                'indexes': [
                    models.Index(fields=['family', 'subject_member'], name='memories_me_family__idx'),
                    models.Index(fields=['family', 'category'], name='memories_me_family_cat_idx'),
                    models.Index(fields=['transcription_status'], name='memories_me_tx_status_idx'),
                ],
            },
        ),
        migrations.CreateModel(
            name='MemoryTranscription',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('provider', models.CharField(default='openai_whisper', max_length=50)),
                ('detected_language', models.CharField(blank=True, max_length=20)),
                ('transcript_text', models.TextField()),
                ('audio_duration_seconds', models.FloatField(blank=True, null=True)),
                ('avg_confidence', models.FloatField(blank=True, null=True)),
                ('raw_response', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('memory', models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='transcription_detail',
                    to='memories.memory',
                )),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
    ]
