---
title: Reading a point cloud
author: ABI Research
aspect_ratio: "16:9"
---
# Reading a point cloud

How a grid of height samples reveals the shape of a hill

## Three coordinates locate each point

- X measures distance east from the origin.
- Y measures distance north from the origin.
- Z measures height above a reference plane.

## A hill takes shape

![Synthetic terrain with a central hill and a smaller ridge](assets/terrain.png)

Each dot represents one sample. The color changes from green to orange as the terrain rises.

## The grid contains 7,200 samples

| Grid dimension | Count |
| --- | --- |
| Columns | 120 |
| Rows | 60 |
| Points | 7,200 |

## Heights along the center row

| Column | Row | Height (m) |
| --- | --- | --- |
| 10 | 30 | 0.29 |
| 40 | 30 | 6.09 |
| 70 | 30 | 4.35 |
| 100 | 30 | 2.16 |

## Two ways to describe the peak

中央付近の山が最も高く、右側には低い尾根があります。

中间附近的山峰最高，右侧有一道较低的山脊。
