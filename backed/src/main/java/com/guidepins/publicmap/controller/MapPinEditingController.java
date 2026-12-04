package com.guidepins.publicmap.controller;

import com.guidepins.auth.domain.AccountIdentity;
import com.guidepins.common.ApiResponse;
import com.guidepins.publicmap.domain.MapPin;
import com.guidepins.publicmap.service.PinEditingService;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

/** 图钉编辑入口；所属地图来自路径，归属地图与角色不接受客户端指定。 */
@RestController
public class MapPinEditingController {
    @Autowired
    private PinEditingService pins;

    @PostMapping(value = "/api/maps/{mapId}/pins", consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    MapPin create(@PathVariable UUID mapId, @Valid @RequestBody PinBody body,
                  @AuthenticationPrincipal AccountIdentity user) {
        return createPin(mapId, body, null, user);
    }

    @PatchMapping(value = "/api/maps/{mapId}/pins/{pinId}", consumes = MediaType.APPLICATION_JSON_VALUE)
    MapPin update(@PathVariable UUID mapId, @PathVariable UUID pinId, @Valid @RequestBody PinBody body,
                  @AuthenticationPrincipal AccountIdentity user) {
        return updatePin(mapId, pinId, body, null, user);
    }

    @PostMapping(value = "/api/maps/{mapId}/pins", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    MapPin createWithImage(@PathVariable UUID mapId, @Valid @RequestPart("pin") PinBody body,
                           @RequestPart("image") MultipartFile image, @AuthenticationPrincipal AccountIdentity user) {
        return createPin(mapId, body, image, user);
    }

    @PatchMapping(value = "/api/maps/{mapId}/pins/{pinId}", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    MapPin updateWithImage(@PathVariable UUID mapId, @PathVariable UUID pinId, @Valid @RequestPart("pin") PinBody body,
                           @RequestPart("image") MultipartFile image, @AuthenticationPrincipal AccountIdentity user) {
        return updatePin(mapId, pinId, body, image, user);
    }

    @GetMapping("/api/maps/{mapId}/pins/{pinId}/image")
    ResponseEntity<Resource> image(@PathVariable UUID mapId, @PathVariable UUID pinId,
                                   @AuthenticationPrincipal AccountIdentity user) {
        return ResponseEntity.ok().contentType(MediaType.IMAGE_PNG).cacheControl(CacheControl.noStore())
                .body(pins.readImage(mapId, pinId, user));
    }

    @DeleteMapping("/api/maps/{mapId}/pins/{pinId}")
    ApiResponse<Void> delete(@PathVariable UUID mapId, @PathVariable UUID pinId,
                             @AuthenticationPrincipal AccountIdentity user) {
        pins.delete(mapId, pinId, user);
        return ApiResponse.success(200, "图钉已删除", null);
    }

    private MapPin createPin(UUID mapId, PinBody body, MultipartFile image, AccountIdentity user) {
        return pins.create(mapId, body.name(), body.description(), body.longitude(), body.latitude(),
                body.imageUrl(), body.removeImage(), image, user);
    }

    private MapPin updatePin(UUID mapId, UUID pinId, PinBody body, MultipartFile image, AccountIdentity user) {
        return pins.update(mapId, pinId, body.name(), body.description(), body.longitude(), body.latitude(),
                body.imageUrl(), body.removeImage(), image, user);
    }

    /** 新客户端通过文件上传或 removeImage 操作配图；省略时保留已有图片。 */
    public record PinBody(@NotBlank @Size(max = 120) String name,
                          @Size(max = 2000) String description,
                          @NotNull Double longitude,
                          @NotNull Double latitude,
                          @Size(max = 2048) String imageUrl,
                          boolean removeImage) {
        public PinBody {
            name = name == null ? null : name.strip();
        }
    }
}
