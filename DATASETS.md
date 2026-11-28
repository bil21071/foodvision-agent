# Dataset checklist

Five downloads. Three go to Google Drive for training on Colab, two stay on your Mac.
Create the folder `MyDrive/foodvision-agent/datasets/` on Google Drive first; the notebook
`notebooks/FoodVision_Training_Colab.ipynb` looks for the exact file names below.

## For Colab (upload to `MyDrive/foodvision-agent/datasets/`)

- [ ] **`fridge.zip`** — detector data, YOLOv8 format.
  Sign in to Roboflow, open **FridgeFoodDetection** on Roboflow Universe (516 fridge photos,
  30 ingredients, MIT licence) and fork it into your workspace. Upload your own 50–80 fridge photos to
  the same project and draw a box around **every** item on the class list, at least 40 boxes per new
  class (tauhu, tempeh, kangkung, chilli). Generate a version with a 70/15/15 train/valid/test split,
  then **Export → YOLOv8 → download zip** and rename it `fridge.zip`.
  Copy the citation from the "Cite This Project" box, and note which test images are your own.
  For a first run you can export the public set alone and add your photos later.

- [ ] **`fresh_rotten.zip`** — freshness classes.
  Kaggle, search **"Fruits fresh and rotten for classification"**
  (https://www.kaggle.com/datasets/sriramr/fruits-fresh-and-rotten-for-classification).
  Press Download and rename the zip `fresh_rotten.zip`. No re-arranging needed: the notebook maps
  `fresh*` folders to `fresh` and `rotten*` folders to `spoiled` and creates the validation split.

- [ ] **`aging/` folder (optional)** — your own photos for the `aging` class.
  Put 5–10 fruits and vegetables on the counter and photograph each once a day for 4–7 days.
  Upload the photos that look past their best but not spoiled to `datasets/aging/`.
  Without it the model trains on two classes (fresh, spoiled); say so in the paper.

- [ ] **`avocado.zip`** — days-left labels.
  'Hass' Avocado Ripening Photographic Dataset, https://data.mendeley.com/datasets/3xd9n945v8
  (14,710 daily photos of 478 avocados plus an Excel sheet). Press **Download All** and rename the
  zip `avocado.zip`.

## For your Mac (project folder)

- [ ] **`data/FoodKeeper-Data.xls`** — shelf-life days.
  Open https://catalog.data.gov/dataset/fsis-foodkeeper-data in your browser, download
  "FoodKeeper Data - English" (Excel) and save it as `data/FoodKeeper-Data.xls`. Then:

  ```bash
  python data/build_shelf_life.py --source data/FoodKeeper-Data.xls --list   # check the matches
  python data/build_shelf_life.py --source data/FoodKeeper-Data.xls          # writes data/shelf_life.json
  ```

  If a class matched the wrong product, pin the right ID in `data/foodkeeper_map.json`
  (for example `{"milk": 123}`) and run the second command again. Note today's date for the reference list.
  Until you do this, `data/shelf_life.json` holds starter values that must not be reported.

- [ ] **`full_dataset.csv`** — recipes for retrieval (RAG).
  Kaggle, search **"RecipeNLG"**; unzip `full_dataset.csv` into the project folder, then:

  ```bash
  python -m memory.recipes --csv full_dataset.csv --limit 5000
  ```

  Run it once. To rebuild the index (for example with another `--limit`), delete the
  `chroma_recipes` folder first. The first run downloads a small embedding model, so it needs internet.

## After training

Copy from Google Drive back into the project folder on your Mac:
`weights/detector.pt`, `weights/freshness.pt`, the whole `results/` folder and
`runs/detect/yolov8n/results.png`. Set `RSL_MAE` in `config.py` to the validation MAE the
notebook prints, then run `python check_setup.py`.
