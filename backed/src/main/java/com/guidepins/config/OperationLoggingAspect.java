package com.guidepins.config;

import com.guidepins.exception.ApiException;
import com.guidepins.exception.ResourceNotFoundException;
import com.guidepins.guideimport.client.GuideAgentClient;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

/** 统一记录离线导出和 Agent 分析调用的耗时及结果。 */
@Aspect
@Component
public class OperationLoggingAspect {
    private static final Logger LOG = LoggerFactory.getLogger("com.guidepins.operations");

    @Around(value = "execution(* com.guidepins.offline.service.OfflineExportService.export(..)) && args(mapId, ..)",
            argNames = "call,mapId")
    public Object logOfflineExport(ProceedingJoinPoint call, UUID mapId) throws Throwable {
        return logOperation(call, "offline_export", "mapId", mapId);
    }

    @Around(value = "execution(* com.guidepins.guideimport.client.GuideAgentClient.analyze(..)) && args(request)",
            argNames = "call,request")
    public Object logAgentAnalysis(ProceedingJoinPoint call, GuideAgentClient.Request request) throws Throwable {
        return logOperation(call, "guide_agent_analyze", "taskId", request == null ? null : request.taskId());
    }

    private Object logOperation(ProceedingJoinPoint call, String operation, String idField, UUID id) throws Throwable {
        long started = System.nanoTime();
        Object result;
        try {
            result = call.proceed();
        } catch (Throwable error) {
            long durationMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started);
            String errorCode = switch (error) {
                case GuideAgentClient.AgentException agentError -> agentError.failure().code();
                case ApiException apiError -> Integer.toString(apiError.status().value());
                case ResourceNotFoundException ignored -> Integer.toString(HttpStatus.NOT_FOUND.value());
                default -> error.getClass().getSimpleName();
            };
            boolean cancelled = GuideAgentClient.ANALYSIS_CANCELLED.equals(errorCode);
            var event = cancelled ? LOG.atInfo() : LOG.atWarn();
            // 仅输出固定字段，避免把攻略原文、文件内容或凭据写入日志。
            event.log("operation={} {}={} durationMs={} outcome={} errorCode={}", operation, idField, id, durationMs,
                    cancelled ? "cancelled" : "failed", errorCode);
            throw error;
        }
        long durationMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started);
        LOG.info("operation={} {}={} durationMs={} outcome=success", operation, idField, id, durationMs);
        return result;
    }
}
