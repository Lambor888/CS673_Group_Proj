import os
import shutil

import torch
from PIL import Image, ImageOps
from transformers import Owlv2ForObjectDetection, Owlv2Processor
import random


class ImagePruner:
    FEATURES = {
        "rooftops": ["a roof top", "a rooftop", "a roof of a building"],
        "signs": ["a sign", "a street sign", "a road sign","a speed limit sign", "A mile indicator"],
        "lamp post": ["a lamp post", "a street lamp", "a street light"],
        "street_markers": ["a street", "a road", "asphalt road"],
        "car": ["a car", "a parked car"],
        "tree": ["a tree"],
        "traffic light": ["a traffic light", "a traffic signal"],
        "power line": ["a power line", "an overhead electrical wire"],
        "people": ["a person", "a pedestrian"],
        "vegetation": ["a plant", "a tree", "a flower"],
        "poles": ["a power pole", "a transformer", "a pole with cables"]
    }

    def __init__(self, image_dir, output_dir="../backend/app/modules/feature_practice/images", model_name="google/owlv2-base-patch16-ensemble", threshold=0.15, batch_size=4, device="cpu", max_per_country=None, max_total=None, seed=0):
        if not os.path.isdir(image_dir):
            raise NotADirectoryError("Not a directory")

        self.image_dir = os.path.normpath(image_dir)
        self.output_dir = os.path.normpath(output_dir)
        self.model_name = model_name
        self.threshold = threshold
        self.batch_size = batch_size
        self.max_per_country = max_per_country
        self.max_total = max_total
        self.seed = seed
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")

        self.processor = None
        self.model = None

    def load_model(self):
        if self.model is None:
            self.processor = Owlv2Processor.from_pretrained(self.model_name)
            self.model = Owlv2ForObjectDetection.from_pretrained(self.model_name)
            self.model.to(self.device)
            self.model.eval()  #set model to eval mode


    def open_image(self, path):
        try:
            with Image.open(path) as img:
                img = ImageOps.exif_transpose(img)
                return img.convert("RGB")
        except Exception:
            return None

    def list_files(self):
        rng = random.Random(self.seed)
        items = []
        for country in sorted(os.listdir(self.image_dir)):
            country_dir = os.path.join(self.image_dir, country)
            if not os.path.isdir(country_dir) or country.lower() in self.FEATURES:
                continue
            paths = []
            for name in sorted(os.listdir(country_dir)):
                path = os.path.join(country_dir, name)
                if os.path.isfile(path):
                    paths.append((country, path))
            if self.max_per_country is not None and len(paths) > self.max_per_country:
                paths = rng.sample(paths, self.max_per_country)
            items.extend(paths)
        if self.max_total is not None and len(items) > self.max_total:
            items = rng.sample(items, self.max_total)
        return items

    def flush(self, imgs, items, queries, feature_slices, threshold, counts):
        all_scores = self.score_batch(imgs, queries)
        for (country, path), scores in zip(items, all_scores):
            for key, indices in feature_slices.items():
                if max(scores[i] for i in indices) >= threshold:
                    dest = os.path.join(self.output_dir, key,
                                        "{}__{}".format(country, os.path.basename(path)))
                    shutil.copy2(path, dest)
                    counts[key] += 1
        imgs.clear()
        items.clear()

    def score_batch(self, images, queries):
        inputs = self.processor(
            text=[queries] * len(images),
            images=images,
            return_tensors="pt",
        ).to(self.device)

        with torch.no_grad():
            outputs = self.model(**inputs)

        probs = torch.sigmoid(outputs.logits) 
        return probs.amax(dim=1).cpu().tolist()


    def prune(self, features, threshold=None):
        threshold = self.threshold if threshold is None else threshold
        files = self.list_files()

        queries, feature_slices = [], {}
        for feature in features:
            key = feature.strip().lower()
            if key not in self.FEATURES:
                raise ValueError("Unknown feature: {}".format(feature))
            for q in self.FEATURES[key]:
                if q not in queries:
                    queries.append(q)
            os.makedirs(os.path.join(self.output_dir, key), exist_ok=True)
            feature_slices[key] = [queries.index(q) for q in self.FEATURES[key]]

        self.load_model()
        counts = {key: 0 for key in feature_slices}
        batch_imgs, batch_items = [], []

        for country, path in files:
            img = self.open_image(path)
            if img is None:
                continue
            batch_imgs.append(img)
            batch_items.append((country, path))
            if len(batch_imgs) >= self.batch_size:
                self.flush(batch_imgs, batch_items, queries, feature_slices, threshold, counts)
        if batch_imgs:
            self.flush(batch_imgs, batch_items, queries, feature_slices, threshold, counts)

        for key, kept in counts.items():
            print("{}: kept {} of {}".format(key, kept, len(files)))
        return counts


if __name__ == "__main__":
    IMAGE_DIR = "./image_archive"
    FEATURES = ["rooftops", "vegetation", "people", "car", "poles"]
    THRESHOLD = 0.2 

    ImagePruner(IMAGE_DIR, max_per_country=5).prune(FEATURES, THRESHOLD)