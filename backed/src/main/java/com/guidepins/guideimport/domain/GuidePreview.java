package com.guidepins.guideimport.domain;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.util.List;
import java.util.UUID;

/** Python 返回的结构化预览。服务间结果通过校验后才进入任务记录。 */
public record GuidePreview(
        @NotNull UUID taskId,
        @NotNull @Pattern(regexp = "complete|partial") String status,
        @NotNull @Size(max = 5) List<@NotNull @Valid Place> places,
        @NotNull @Min(0) @Max(30) Integer poiQueriesUsed,
        @NotNull @Min(0) @Max(30) Integer poiBudgetRemaining,
        @NotNull @Size(max = 30) List<@NotNull @Valid Query> queries,
        @Size(max = 200) String warning) {

    public record Place(
            @NotBlank @Size(max = 120) String name,
            @NotBlank @Size(max = 250) String evidence,
            @Size(max = 400) String description,
            @NotNull @Pattern(regexp = "matched|needs_confirmation|unresolved") String status,
            @NotNull @Pattern(regexp = "found|empty|error|not_searched|budget_exhausted") String searchStatus,
            @NotNull @Size(max = 5) List<@NotNull @Valid Candidate> candidates,
            @Size(max = 32) String recommendedRef,
            @NotBlank @Size(max = 400) String reason) {}

    public record Candidate(
            @NotBlank @Size(max = 32) String ref,
            @NotBlank @Size(max = 128) String poiId,
            @NotBlank @Size(max = 512) String name,
            @Size(max = 1024) String address,
            @Size(max = 512) String category,
            @Size(max = 128) String district,
            @Valid Coordinates coordinates) {}

    /** 坐标由 Agent 转为 WGS84，未获有效坐标时候选仍可展示。 */
    public record Coordinates(@NotNull Double longitude, @NotNull Double latitude) {
        public boolean inRange() {
            return longitude != null && longitude >= -180 && longitude <= 180
                    && latitude != null && latitude >= -90 && latitude <= 90;
        }
    }

    public record Query(
            @NotNull @Min(1) @Max(30) Integer requestNo,
            @NotBlank @Size(max = 120) String place,
            @NotBlank @Size(max = 80) String keywords,
            @NotNull @Pattern(regexp = "matches|empty|error") String status,
            @NotNull @Min(0) @Max(25) Integer candidateCount,
            @Size(max = 80) String errorCode) {}
}
