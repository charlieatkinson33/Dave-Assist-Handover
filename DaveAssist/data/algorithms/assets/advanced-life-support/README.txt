Place ALS media files in this folder using these exact filenames:

- als-overview.png   (shown to all)
- als-adult.pdf      (shown when audience=adult)
- als-child.pdf      (shown when audience=child)

How it works:
- The algorithm JSON file (advanced-life-support.json) maps media by filename.
- The app serves files from: data/algorithms/assets/advanced-life-support/
- Audience filtering uses each media item's "audience" field (all/adult/child).
