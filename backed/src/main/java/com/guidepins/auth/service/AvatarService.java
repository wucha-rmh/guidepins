package com.guidepins.auth.service;

import com.guidepins.auth.domain.AccountIdentity;
import com.guidepins.auth.mapper.AuthDataMapper;
import com.guidepins.auth.mapper.AvatarFileStore;
import com.guidepins.exception.ApiException;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import javax.imageio.ImageIO;
import javax.imageio.stream.MemoryCacheImageInputStream;
import org.springframework.core.io.Resource;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.web.multipart.MultipartFile;

/** 校验与统一头像格式，协调文件和数据库事务；不改变身份、角色或其他账号属性。 */
@Service
public class AvatarService {
    private static final long MAX_BYTES = 5L * 1024 * 1024;
    /** 与前端裁剪输出一致，保留高分屏下的头像细节。 */
    private static final int AVATAR_SIZE = 512;
    private final AuthDataMapper accounts;
    private final AvatarFileStore files;

    public AvatarService(AuthDataMapper accounts, AvatarFileStore files) {
        this.accounts = accounts;
        this.files = files;
    }

    @Transactional
    public AccountIdentity upload(AccountIdentity user, MultipartFile file) {
        if (user == null) throw new ApiException(HttpStatus.UNAUTHORIZED, "请先登录");
        byte[] png = normalize(file);
        var account = accounts.lockAccount(user.id())
                .orElseThrow(() -> new ApiException(HttpStatus.UNAUTHORIZED, "账号不可用"));
        String key = files.save(png);
        // 新文件写完才改变数据库引用；提交后清旧文件，回滚则清新文件。
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override public void afterCompletion(int status) {
                if (status == STATUS_COMMITTED) files.delete(account.avatarPath());
                else if (status == STATUS_ROLLED_BACK) files.delete(key);
            }
        });
        return accounts.updateAvatar(user.id(), key).identity();
    }

    public Resource read(AccountIdentity user) {
        if (user == null) throw new ApiException(HttpStatus.UNAUTHORIZED, "请先登录");
        return files.read(user.avatarPath());
    }

    private byte[] normalize(MultipartFile file) {
        if (file.isEmpty()) throw invalid("请选择图片");
        if (file.getSize() > MAX_BYTES) throw new ApiException(HttpStatus.PAYLOAD_TOO_LARGE, "头像图片不能超过 5MB");
        try (var input = new MemoryCacheImageInputStream(new ByteArrayInputStream(file.getBytes()))) {
            var readers = ImageIO.getImageReaders(input);
            if (!readers.hasNext()) throw invalid("请选择有效的 JPEG 或 PNG 图片");
            var reader = readers.next();
            try {
                String format = reader.getFormatName();
                if (!format.equalsIgnoreCase("JPEG") && !format.equalsIgnoreCase("PNG")) throw invalid("仅支持 JPEG 或 PNG 图片");
                reader.setInput(input, true, true);
                int width = reader.getWidth(0), height = reader.getHeight(0);
                // 解码前检查像素数，避免小文件携带异常巨大的图片尺寸。
                if (width < 1 || height < 1 || width > 8192 || height > 8192 || (long) width * height > 16_000_000) {
                    throw invalid("图片尺寸过大，请选择不超过 1600 万像素的图片");
                }
                BufferedImage source = reader.read(0);
                int side = Math.min(width, height), x = (width - side) / 2, y = (height - side) / 2;
                var target = new BufferedImage(AVATAR_SIZE, AVATAR_SIZE, BufferedImage.TYPE_INT_ARGB);
                var graphics = target.createGraphics();
                try {
                    graphics.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BICUBIC);
                    graphics.drawImage(source, 0, 0, AVATAR_SIZE, AVATAR_SIZE, x, y, x + side, y + side, null);
                } finally { graphics.dispose(); source.flush(); }
                var output = new ByteArrayOutputStream();
                try { ImageIO.write(target, "PNG", output); }
                finally { target.flush(); }
                return output.toByteArray();
            } finally { reader.dispose(); }
        } catch (IOException | IllegalArgumentException error) {
            throw invalid("图片无法读取，请重新选择 JPEG 或 PNG 图片");
        }
    }

    private ApiException invalid(String message) { return new ApiException(HttpStatus.BAD_REQUEST, message); }
}
