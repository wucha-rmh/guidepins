package com.guidepins.guideimport.domain;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** 待保存的地点。坐标来源是预览候选或用户在地图上的手动落点。 */
public record GuideImportSelection(
        @NotBlank @Size(max = 120) String placeName,
        @NotBlank @Size(max = 120) String name,
        @Size(max = 2000) String description,
        @Size(max = 32) String candidateRef,
        @Valid GuidePreview.Coordinates manualCoordinates) {}
