# Demo assets

`demo.gif` is the README demo walkthrough for Optz-Spark. It is recorded against
the curated synthetic Spark 3.5 workloads in `spark-jobs/` running on the local
Docker stack — no private or production telemetry appears in the recording.

## Re-recording

The GIF is produced by running the live local stack (`make local`), driving the
real frontend with headless Chrome over CDP at `1600x960`, and encoding the
captured frames into a looping `1200x720` GIF. Recording scaffolding stays out
of the repository; the only committed media asset is `demo.gif` itself.

To refresh it, start `make local`, run the curated workloads, capture the
walkthrough across Home, Jobs, Job Detail, Run Diagnosis, Architecture, and
Evals, and re-encode at `1200x720`:

```bash
ffmpeg -i recording.webm -vf "fps=12,scale=1200:-1:flags=lanczos" assets/demo.gif
```
