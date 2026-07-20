# =========================================================================== #
# Media storage — persistent, shared backing for MEDIA_ROOT.                  #
#                                                                             #
# genos-api stores user uploads (avatars, task attachments, custom + default  #
# emoji) as FileFields under MEDIA_ROOT and serves them straight from disk    #
# (apis/urls.py serve_media, in prod too — NOT the DEBUG-gated static()       #
# helper). On Railway MEDIA_ROOT is a persistent Volume; on Cloud Run we back #
# it with this bucket, mounted via a GCS FUSE volume (execution_environment   #
# GEN2) on the api SERVICE and the genos-seed-emoji JOB. Without it MEDIA_ROOT #
# is the ephemeral per-instance disk: every upload is lost on redeploy and    #
# invisible across the up-to-4 api instances.                                 #
#                                                                             #
# Private: bytes are served through Django (which reads the mount), not from  #
# public GCS. Follow-up if this ever needs CDN-grade delivery: swap to        #
# django-storages + a signed-URL/CDN backend and drop the volume (see the     #
# MEDIA_ROOT comment in genos-api apis/settings.py).                          #
# =========================================================================== #

resource "google_storage_bucket" "media" {
  name                        = "${var.project_id}-media"
  location                    = var.region
  uniform_bucket_level_access = true
  # Media is referenced by DB rows AND baked into note/message bodies; deleting
  # objects would 404 those. Never auto-expire — prune deliberately. Keep the
  # bucket on teardown too (it holds real uploads); flip if you truly want it
  # destroyable with the env.
  force_destroy = false
}

# The Cloud Run runtime SA mounts the bucket read-write via GCS FUSE: the api
# service writes on upload + reads on every /media GET, and the seed job writes
# the default-emoji images. objectAdmin covers get/create/delete.
resource "google_storage_bucket_iam_member" "run_media" {
  bucket = google_storage_bucket.media.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.run.email}"
}
