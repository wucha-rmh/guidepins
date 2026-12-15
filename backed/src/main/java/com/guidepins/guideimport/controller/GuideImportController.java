package com.guidepins.guideimport.controller;

import com.guidepins.auth.domain.AccountIdentity;
import com.guidepins.guideimport.domain.GuideImportSelection;
import com.guidepins.guideimport.domain.GuideImportTask;
import com.guidepins.guideimport.domain.GuideImportTask.Target;
import com.guidepins.guideimport.service.GuideImportService;
import com.guidepins.guideimport.service.GuideImportService.SavedGuideImport;
import com.guidepins.publicmap.domain.MapPin;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.net.URI;
import java.util.List;
import java.util.UUID;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/** 提供攻略预览、任务停止与确认导入接口。 */
@RestController
public class GuideImportController {
    private static final String MAP_IMPORTS = "/api/maps/{mapId}/pin-imports";
    private static final String CITY_IMPORTS = "/api/cities/{cityId}/pin-imports";
    private final GuideImportService imports;

    public GuideImportController(GuideImportService imports) {
        this.imports = imports;
    }

    @PostMapping({MAP_IMPORTS, CITY_IMPORTS})
    ResponseEntity<GuideImportTask> create(@PathVariable(required = false) UUID mapId,
                                           @PathVariable(required = false) UUID cityId,
                                           @Valid @RequestBody ImportBody body, @AuthenticationPrincipal AccountIdentity user) {
        var task = imports.create(new Target(mapId, cityId), user, body.guideUrl(), body.guideText());
        String target = mapId == null ? "/api/cities/" + cityId : "/api/maps/" + mapId;
        var location = URI.create(target + "/pin-imports/" + task.importId());
        return ResponseEntity.accepted().location(location).cacheControl(CacheControl.noStore()).body(task);
    }

    @GetMapping({MAP_IMPORTS + "/{importId}", CITY_IMPORTS + "/{importId}"})
    ResponseEntity<GuideImportTask> get(@PathVariable(required = false) UUID mapId,
                                        @PathVariable(required = false) UUID cityId, @PathVariable UUID importId,
                                        @AuthenticationPrincipal AccountIdentity user) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(imports.get(new Target(mapId, cityId), importId, user));
    }

    @DeleteMapping({MAP_IMPORTS + "/{importId}", CITY_IMPORTS + "/{importId}"})
    ResponseEntity<GuideImportTask> cancel(@PathVariable(required = false) UUID mapId,
                                           @PathVariable(required = false) UUID cityId, @PathVariable UUID importId,
                                           @AuthenticationPrincipal AccountIdentity user) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(imports.cancel(new Target(mapId, cityId), importId, user));
    }

    @PostMapping(MAP_IMPORTS + "/{importId}/confirm")
    ResponseEntity<List<MapPin>> confirm(@PathVariable UUID mapId, @PathVariable UUID importId,
                                         @Valid @RequestBody ConfirmBody body,
                                         @AuthenticationPrincipal AccountIdentity user) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(imports.confirm(mapId, importId, user, body.places()));
    }

    @PostMapping({MAP_IMPORTS + "/{importId}/create-map", CITY_IMPORTS + "/{importId}/create-map"})
    ResponseEntity<SavedGuideImport> createMap(@PathVariable(required = false) UUID mapId,
                                              @PathVariable(required = false) UUID cityId, @PathVariable UUID importId,
                                              @Valid @RequestBody CreateMapBody body,
                                              @AuthenticationPrincipal AccountIdentity user) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(imports.createMap(new Target(mapId, cityId), importId, user, body.name(), body.places()));
    }

    public record ImportBody(@Size(max = 2083) String guideUrl,
                             @Size(max = 40_000) String guideText) {}

    public record ConfirmBody(@NotNull @Size(min = 1, max = 5)
                              List<@NotNull @Valid GuideImportSelection> places) {}

    public record CreateMapBody(@NotBlank @Size(max = 120) String name, @NotNull @Size(min = 1, max = 5)
                                List<@NotNull @Valid GuideImportSelection> places) {
        public CreateMapBody {
            name = name == null ? null : name.strip();
        }
    }
}
