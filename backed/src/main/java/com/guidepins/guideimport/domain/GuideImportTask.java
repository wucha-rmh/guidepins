package com.guidepins.guideimport.domain;

import com.fasterxml.jackson.annotation.JsonValue;
import java.time.Instant;
import java.util.Locale;
import java.util.UUID;

/** 轮询返回的一次任务快照。 */
public record GuideImportTask(UUID importId, UUID mapId, UUID cityId, Status status, Instant createdAt,
                              Instant finishedAt, Instant expiresAt, GuidePreview preview, Failure error) {
    /** 对应发起任务的接口路径，城市任务尚未绑定地图。 */
    public record Target(UUID mapId, UUID cityId) {}

    public enum Status {
        QUEUED, RUNNING, CANCELLING, CANCELLED, COMPLETED, FAILED;

        @JsonValue
        public String wireValue() {
            return name().toLowerCase(Locale.ROOT);
        }
    }

    public record Failure(String code, String message) {}
}
