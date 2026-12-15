package com.guidepins.guideimport.service;

import com.guidepins.auth.domain.AccountIdentity;
import com.guidepins.city.service.CityService;
import com.guidepins.exception.ApiException;
import com.guidepins.exception.ResourceNotFoundException;
import com.guidepins.guideimport.client.GuideAgentClient;
import com.guidepins.guideimport.domain.GuideImportSelection;
import com.guidepins.guideimport.domain.GuideImportTask;
import com.guidepins.guideimport.domain.GuideImportTask.Failure;
import com.guidepins.guideimport.domain.GuideImportTask.Status;
import com.guidepins.guideimport.domain.GuideImportTask.Target;
import com.guidepins.guideimport.domain.GuidePreview;
import com.guidepins.publicmap.domain.ManagedMap;
import com.guidepins.publicmap.domain.MapPin;
import com.guidepins.publicmap.service.PinEditingService;
import com.guidepins.publicmap.service.PinEditingService.NewPin;
import com.guidepins.publicmap.service.PublicMapService;
import jakarta.annotation.PreDestroy;
import java.net.URI;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.client.RestClientException;

/** 单实例管理有界预览队列。完成后的快照供创建者轮询。 */
@Service
public class GuideImportService {
    private static final Logger LOG = LoggerFactory.getLogger(GuideImportService.class);
    private static final Duration RETENTION = Duration.ofMinutes(30);
    private static final int MAX_RETAINED_TASKS = 100;
    private final Map<UUID, Task> tasks = new HashMap<>();
    private final ThreadPoolExecutor workers = new ThreadPoolExecutor(
            2, 2, 0, TimeUnit.SECONDS, new ArrayBlockingQueue<>(8),
            Thread.ofPlatform().name("guide-import-", 1).factory());
    private final PublicMapService maps;
    private final CityService cities;
    private final GuideAgentClient agent;
    private final PinEditingService pins;
    private final TransactionTemplate writes;
    private final Clock clock;
    private final int poiBudget;

    public GuideImportService(PublicMapService maps, CityService cities, GuideAgentClient agent,
                              PinEditingService pins, Clock clock, PlatformTransactionManager transactions,
                              @Value("${guidepins.guide-import.poi-budget}") int poiBudget) {
        if (poiBudget < 1 || poiBudget > 30) {
            throw new IllegalArgumentException("Agent 查询额度必须在 1 至 30 之间");
        }
        this.maps = maps;
        this.cities = cities;
        this.agent = agent;
        this.pins = pins;
        this.writes = new TransactionTemplate(transactions);
        this.writes.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        this.clock = clock;
        this.poiBudget = poiBudget;
    }

    public GuideImportTask create(Target target, AccountIdentity user, String guideUrl, String guideText) {
        requireUser(user);
        UUID cityId = target.mapId() == null ? target.cityId() : maps.requireEditor(target.mapId(), user).cityId();
        String url = validateUrl(guideUrl);
        String text = validateText(guideText);
        if (url == null && text == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请提供攻略链接或正文");
        }
        String cityAdcode = cities.get(cityId).code();
        var id = UUID.randomUUID();
        var request = new GuideAgentClient.Request(id, url, cityAdcode, poiBudget, text);
        return enqueue(target, cityId, user.id(), request);
    }

    public GuideImportTask get(Target target, UUID importId, AccountIdentity user) {
        return requireTask(target, importId, user).snapshot;
    }

    public GuideImportTask cancel(Target target, UUID importId, AccountIdentity user) {
        var task = requireTask(target, importId, user);
        if (task.requestStop(workers, clock.instant())) {
            try {
                agent.cancel(importId);
            } catch (RestClientException error) {
                if (task.stopFailed()) {
                    throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "暂时无法停止攻略分析，请重试");
                }
            }
        }
        return task.snapshot;
    }

    public List<MapPin> confirm(UUID mapId, UUID importId, AccountIdentity user, List<GuideImportSelection> places) {
        return save(new Target(mapId, null), importId, user, null, places).pins();
    }

    public SavedGuideImport createMap(Target target, UUID importId, AccountIdentity user, String name,
                                      List<GuideImportSelection> places) {
        return save(target, importId, user, name, places);
    }

    /** 新建地图时返回地图本身，原地图导入只用已保存的图钉。 */
    public record SavedGuideImport(ManagedMap map, List<MapPin> pins) {}

    private record Confirmation(String mapName, List<GuideImportSelection> selections) {}

    private SavedGuideImport save(Target target, UUID importId, AccountIdentity user, String mapName,
                                  List<GuideImportSelection> places) {
        var task = requireTask(target, importId, user);
        // 只串行处理同一个任务。事务提交后才发布结果，失败的请求仍可重新确认。
        synchronized (task) {
            if (task.expired(clock.instant())) {
                throw new ResourceNotFoundException("Guide import expired");
            }
            if (task.snapshot.status() != Status.COMPLETED) {
                throw new ApiException(HttpStatus.CONFLICT, "攻略预览尚未就绪，无法导入图钉");
            }
            var confirmation = new Confirmation(mapName,
                    places.stream().sorted(Comparator.comparing(GuideImportSelection::placeName)).toList());
            if (task.saved != null) {
                if (task.confirmation.equals(confirmation)) {
                    return task.saved;
                }
                throw new ApiException(HttpStatus.CONFLICT, "这份攻略已导入，请刷新地图查看已保存的图钉");
            }
            var selectedNames = new HashSet<String>();
            var preview = task.snapshot.preview();
            var newPins = places.stream().map(selection -> {
                if (!selectedNames.add(selection.placeName())) {
                    throw new ApiException(HttpStatus.BAD_REQUEST, "同一个攻略地点只能导入一次");
                }
                return resolvePin(preview, selection);
            }).toList();
            var saved = writes.execute(ignored -> {
                // 地图和图钉同一事务提交，地点保存失败时也回收新地图。
                var map = mapName == null ? null : maps.create(task.snapshot.cityId(), mapName, "private", user);
                UUID destination = map == null ? target.mapId() : map.id();
                return new SavedGuideImport(map, pins.createBatch(destination, newPins, user));
            });
            task.confirmation = confirmation;
            task.saved = saved;
            return saved;
        }
    }

    private static NewPin resolvePin(GuidePreview preview, GuideImportSelection selection) {
        var place = preview.places().stream().filter(item -> item.name().equals(selection.placeName())).findFirst()
                .orElseThrow(() -> new ApiException(HttpStatus.BAD_REQUEST, "所选地点不属于本次攻略预览"));
        boolean usesCandidate = selection.candidateRef() != null;
        var coordinates = selection.manualCoordinates();
        if (usesCandidate == (coordinates != null)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请为每个地点选择一项候选或手动落点");
        }
        if (usesCandidate) {
            // 候选坐标只能来自本次预览中对应地点的记录。
            coordinates = place.candidates().stream().filter(item -> item.ref().equals(selection.candidateRef()))
                    .filter(item -> item.coordinates() != null).map(GuidePreview.Candidate::coordinates).findFirst()
                    .orElseThrow(() -> new ApiException(HttpStatus.BAD_REQUEST, "所选候选不属于该地点或没有可用坐标"));
        }
        if (!coordinates.inRange()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "所选地点坐标超出范围");
        }
        return new NewPin(selection.name(), selection.description(), coordinates.longitude(), coordinates.latitude());
    }

    private Task requireTask(Target target, UUID importId, AccountIdentity user) {
        requireUser(user);
        var task = find(importId);
        if (task == null || !task.creator.equals(user.id()) || !task.target.equals(target)) {
            throw new ResourceNotFoundException("Guide import not found");
        }
        if (target.mapId() != null) maps.requireEditor(target.mapId(), user);
        return task;
    }

    private static void requireUser(AccountIdentity user) {
        if (user == null) throw new ApiException(HttpStatus.UNAUTHORIZED, "请先登录");
    }

    private synchronized GuideImportTask enqueue(Target target, UUID cityId, UUID creator, GuideAgentClient.Request request) {
        removeExpired();
        if (tasks.size() >= MAX_RETAINED_TASKS) {
            throw busy();
        }
        var queued = new GuideImportTask(request.taskId(), target.mapId(), cityId, Status.QUEUED,
                clock.instant(), null, null, null, null);
        var task = new Task(target, creator, queued);
        task.job = () -> analyze(task, request);
        tasks.put(request.taskId(), task);
        try {
            workers.execute(task.job);
        } catch (RejectedExecutionException error) {
            tasks.remove(request.taskId());
            throw busy();
        }
        return queued;
    }

    private void analyze(Task task, GuideAgentClient.Request request) {
        if (!task.start()) {
            return;
        }
        try {
            GuidePreview preview = agent.analyze(request);
            task.finish(Status.COMPLETED, clock.instant(), preview, null);
        } catch (GuideAgentClient.AgentException error) {
            if (GuideAgentClient.ANALYSIS_CANCELLED.equals(error.failure().code())) {
                task.finish(Status.CANCELLED, clock.instant(), null, null);
            } else {
                task.finish(Status.FAILED, clock.instant(), null, error.failure());
            }
        } catch (RuntimeException error) {
            LOG.error("攻略分析任务 {} 处理异常，类型 {}", request.taskId(), error.getClass().getSimpleName());
            task.finish(Status.FAILED, clock.instant(), null, new Failure("AGENT_REQUEST_FAILED", "攻略分析失败，请稍后重试"));
        }
    }

    private synchronized Task find(UUID id) {
        var task = tasks.get(id);
        if (task != null && task.expired(clock.instant())) {
            tasks.remove(id);
            return null;
        }
        return task;
    }

    @Scheduled(fixedDelay = 60_000)
    synchronized void removeExpired() {
        Instant now = clock.instant();
        tasks.values().removeIf(task -> task.expired(now));
    }

    @PreDestroy
    void stopWorkers() {
        workers.shutdownNow();
    }

    private static String validateUrl(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        String clean = value.strip();
        try {
            var url = URI.create(clean);
            if ("https".equalsIgnoreCase(url.getScheme()) && url.getHost() != null && url.getUserInfo() == null) {
                return clean;
            }
        } catch (IllegalArgumentException ignored) {
            // 统一返回业务参数错误。
        }
        throw new ApiException(HttpStatus.BAD_REQUEST, "请提供有效的 HTTPS 攻略链接");
    }

    private static String validateText(String text) {
        if (text == null || text.isBlank()) {
            return null;
        }
        String clean = text.strip();
        if (clean.codePointCount(0, clean.length()) > 20_000) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "攻略正文长度需在 1 至 20000 字符之间");
        }
        return clean;
    }

    private static ApiException busy() {
        return new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "攻略分析任务已满，请稍后重试");
    }

    private static final class Task {
        private final Target target;
        private final UUID creator;
        // 后台线程一次发布完整快照，轮询不会混读状态与结果。
        private volatile GuideImportTask snapshot;
        private Runnable job;
        private Confirmation confirmation;
        private SavedGuideImport saved;

        private Task(Target target, UUID creator, GuideImportTask snapshot) {
            this.target = target;
            this.creator = creator;
            this.snapshot = snapshot;
        }

        private boolean expired(Instant now) {
            Instant expiresAt = snapshot.expiresAt();
            return expiresAt != null && !expiresAt.isAfter(now);
        }

        private synchronized boolean start() {
            if (snapshot.status() != Status.QUEUED) {
                return false;
            }
            job = null;
            update(Status.RUNNING, null, null, null);
            return true;
        }

        // 排队任务直接退出队列，运行中的任务等待 Agent 返回最终状态。
        private synchronized boolean requestStop(ThreadPoolExecutor workers, Instant now) {
            if (snapshot.status() == Status.QUEUED) {
                workers.remove(job);
                job = null;
                update(Status.CANCELLED, now, null, null);
            } else if (snapshot.status() == Status.RUNNING) {
                update(Status.CANCELLING, null, null, null);
                return true;
            }
            return false;
        }

        private synchronized boolean stopFailed() {
            if (snapshot.status() != Status.CANCELLING) {
                return false;
            }
            update(Status.RUNNING, null, null, null);
            return true;
        }

        private synchronized void finish(Status status, Instant finished, GuidePreview preview, Failure error) {
            if (snapshot.status() == Status.RUNNING || snapshot.status() == Status.CANCELLING) {
                update(status, finished, preview, error);
            }
        }

        private void update(Status status, Instant finished, GuidePreview preview, Failure error) {
            var previous = snapshot;
            snapshot = new GuideImportTask(previous.importId(), previous.mapId(), previous.cityId(), status, previous.createdAt(),
                    finished, finished == null ? null : finished.plus(RETENTION), preview, error);
        }
    }
}
