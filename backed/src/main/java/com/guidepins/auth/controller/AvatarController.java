package com.guidepins.auth.controller;

import com.guidepins.auth.domain.AccountIdentity;
import com.guidepins.auth.service.AvatarService;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

/** 头像只按当前会话账号读写，不接收目标用户 ID 或文件路径。 */
@RestController
@RequestMapping("/api/auth/avatar")
public class AvatarController {
    private final AvatarService avatars;
    public AvatarController(AvatarService avatars) { this.avatars = avatars; }

    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    AccountIdentity upload(@AuthenticationPrincipal AccountIdentity user, @RequestParam("file") MultipartFile file) {
        return avatars.upload(user, file);
    }

    @GetMapping
    ResponseEntity<Resource> image(@AuthenticationPrincipal AccountIdentity user) {
        return ResponseEntity.ok().contentType(MediaType.IMAGE_PNG).cacheControl(CacheControl.noStore())
                .body(avatars.read(user));
    }
}
