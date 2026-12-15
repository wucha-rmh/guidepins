package com.guidepins.guideimport.client;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.guidepins.guideimport.domain.GuideImportTask.Failure;
import com.guidepins.guideimport.domain.GuidePreview;
import jakarta.validation.Validator;
import java.io.IOException;
import java.net.SocketTimeoutException;
import java.time.Duration;
import java.util.HashSet;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

/** 负责内部 HTTP 契约、Agent 失败转换和预览校验。 */
@Component
public class GuideAgentClient {
    public static final String ANALYSIS_CANCELLED = "ANALYSIS_CANCELLED";
    private static final int MAX_RESPONSE_BYTES = 256 * 1024;
    private final RestClient http;
    private final RestClient control;
    private final ObjectMapper json;
    private final Validator validator;

    public GuideAgentClient(ObjectMapper json, Validator validator,
                            @Value("${guidepins.guide-import.agent-url}") String agentUrl,
                            @Value("${guidepins.guide-import.agent-timeout-seconds}") int timeoutSeconds) {
        if (timeoutSeconds < 1) {
            throw new IllegalArgumentException("Agent HTTP 超时必须大于 0 秒");
        }
        this.http = client(agentUrl, timeoutSeconds);
        this.control = client(agentUrl, 5);
        this.json = json;
        this.validator = validator;
    }

    /** 目标城市与额度由 Java 选定，Python 使用同一个任务 ID 写查询记录。 */
    public record Request(UUID taskId, String guideUrl, String cityAdcode, int poiBudget, String guideText) {}

    private static RestClient client(String url, int readTimeoutSeconds) {
        var requests = new SimpleClientHttpRequestFactory();
        requests.setConnectTimeout(Duration.ofSeconds(3));
        requests.setReadTimeout(Duration.ofSeconds(readTimeoutSeconds));
        return RestClient.builder().baseUrl(url).requestFactory(requests).build();
    }

    public void cancel(UUID taskId) {
        control.delete().uri("/internal/guide-imports/{taskId}", taskId).retrieve().toBodilessEntity();
    }

    public GuidePreview analyze(Request request) {
        try {
            return http.post().uri("/internal/guide-imports/analyze")
                    .contentType(MediaType.APPLICATION_JSON).accept(MediaType.APPLICATION_JSON)
                    .body(request)
                    .exchange((sent, response) -> {
                        byte[] body = response.getBody().readNBytes(MAX_RESPONSE_BYTES + 1);
                        if (body.length > MAX_RESPONSE_BYTES) {
                            throw invalidPreview();
                        }
                        if (!response.getStatusCode().is2xxSuccessful()) {
                            throw upstreamFailure(body);
                        }
                        return readPreview(body, request);
                    });
        } catch (ResourceAccessException error) {
            if (error.getMostSpecificCause() instanceof SocketTimeoutException) {
                throw failure("ANALYSIS_TIMEOUT", "攻略分析超时，请稍后重试");
            }
            throw failure("AGENT_UNAVAILABLE", "攻略分析服务暂时不可用，请稍后重试");
        } catch (RestClientException error) {
            throw failure("AGENT_REQUEST_FAILED", "攻略分析请求失败，请稍后重试");
        }
    }

    private GuidePreview readPreview(byte[] body, Request request) {
        GuidePreview preview;
        try {
            preview = json.readValue(body, GuidePreview.class);
        } catch (IOException error) {
            throw invalidPreview();
        }
        if (preview == null || !validator.validate(preview).isEmpty()
                || !request.taskId().equals(preview.taskId())
                || preview.poiQueriesUsed() + preview.poiBudgetRemaining() != request.poiBudget()
                || preview.queries().size() != preview.poiQueriesUsed()) {
            throw invalidPreview();
        }
        for (int i = 0; i < preview.queries().size(); i++) {
            if (preview.queries().get(i).requestNo() != i + 1) {
                throw invalidPreview();
            }
        }
        var places = new HashSet<String>();
        for (var place : preview.places()) {
            if (!places.add(place.name())) {
                throw invalidPreview();
            }
            validateCandidates(place);
        }
        return preview;
    }

    private void validateCandidates(GuidePreview.Place place) {
        // 预选必须属于该地点并能落图，待用户确认的候选可以暂缺坐标。
        var refs = new HashSet<String>();
        var ids = new HashSet<String>();
        boolean recommendationHasCoordinates = false;
        for (var candidate : place.candidates()) {
            if (!refs.add(candidate.ref()) || !ids.add(candidate.poiId())
                    || (candidate.coordinates() != null && !candidate.coordinates().inRange())) {
                throw invalidPreview();
            }
            if (candidate.ref().equals(place.recommendedRef()) && candidate.coordinates() != null) {
                recommendationHasCoordinates = true;
            }
        }
        boolean invalid = switch (place.status()) {
            case "matched" -> !recommendationHasCoordinates;
            case "needs_confirmation" -> refs.isEmpty() || place.recommendedRef() != null;
            case "unresolved" -> !refs.isEmpty() || place.recommendedRef() != null;
            default -> true;
        };
        if (invalid) {
            throw invalidPreview();
        }
    }

    private AgentException upstreamFailure(byte[] body) {
        String code;
        try {
            var document = json.readTree(body);
            code = document == null ? "" : document.path("error").path("code").asText();
        } catch (IOException error) {
            return failure("AGENT_REQUEST_FAILED", "攻略分析服务返回了错误，请稍后重试");
        }
        // 只向调用方返回约定的错误码和业务提示，避免传递上游内部信息。
        return switch (code) {
            case ANALYSIS_CANCELLED -> failure(code, "攻略分析已停止");
            case "GUIDE_LOGIN_REQUIRED" -> failure(code, "小红书要求登录，请提供攻略正文后重试");
            case "GUIDE_ACCESS_DENIED" -> failure(code, "攻略网站限制访问此页面，请提供攻略正文");
            case "GUIDE_SOURCE_UNSUPPORTED" -> failure(code, "暂未接入该站点，请粘贴攻略正文");
            case "UNSUPPORTED_GUIDE_URL" -> failure(code, "无法识别这条攻略链接，请核对链接或粘贴正文");
            case "INVALID_REQUEST" -> failure(code, "攻略链接、正文或分析参数不符合要求");
            case "GUIDE_TOO_LARGE" -> failure(code, "攻略超出读取大小限制，请提供相关正文");
            case "GUIDE_FETCH_FAILED", "GUIDE_TEXT_UNAVAILABLE", "GUIDE_REDIRECT_LIMIT" ->
                    failure(code, "无法读取攻略正文，请检查链接或提供正文");
            case "ANALYSIS_TIMEOUT" -> failure(code, "攻略分析超时，请稍后重试");
            case "AGENT_STEP_LIMIT" -> failure(code, "攻略分析达到执行步数上限，请缩短攻略内容后重试");
            case "POI_HISTORY_UNAVAILABLE" -> failure(code, "地点查询记录服务暂时不可用，请稍后重试");
            case "INVALID_AGENT_OUTPUT", "INVALID_AGENT_EVIDENCE", "INVALID_AGENT_CANDIDATE" -> invalidPreview();
            default -> failure("AGENT_REQUEST_FAILED", "攻略分析服务返回了错误，请稍后重试");
        };
    }

    private static AgentException invalidPreview() {
        return failure("AGENT_INVALID_RESPONSE", "攻略分析结果格式无效，请稍后重试");
    }

    private static AgentException failure(String code, String message) {
        return new AgentException(new Failure(code, message));
    }

    public static final class AgentException extends RuntimeException {
        private final Failure failure;

        private AgentException(Failure failure) {
            super(failure.message());
            this.failure = failure;
        }

        public Failure failure() {
            return failure;
        }
    }
}
