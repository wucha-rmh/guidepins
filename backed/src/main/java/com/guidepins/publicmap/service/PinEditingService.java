package com.guidepins.publicmap.service;

import com.guidepins.auth.domain.AccountIdentity;
import com.guidepins.common.RasterImage;
import com.guidepins.exception.ApiException;
import com.guidepins.exception.ResourceNotFoundException;
import com.guidepins.publicmap.domain.ManagedMap;
import com.guidepins.publicmap.domain.MapPin;
import com.guidepins.publicmap.mapper.PublicMapDataMapper;
import com.guidepins.publicmap.mapper.PinImageFiles;
import java.net.URI;
import java.util.List;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.Resource;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.web.multipart.MultipartFile;

/**
 * 图钉编辑业务：校验客户端字段，把写入结果翻译成 403 或 404。
 * 权限判断本身留在写入 SQL 里，服务层只负责把“写不进去”解释成用户能看懂的状态。
 */
@Service
public class PinEditingService {
    private static final int NAME_LIMIT = 120;
    private static final int DESCRIPTION_LIMIT = 2000;

    @Autowired
    private PublicMapDataMapper maps;
    @Autowired
    private PinImageFiles files;

    /** 落钉：图钉归属由路径中的地图决定，客户端不能指定所属地图。 */
    @Transactional
    public MapPin create(UUID mapId, String name, String description, Double longitude, Double latitude,
                         String imageUrl, boolean removeImage, MultipartFile file, AccountIdentity user) {
        requireUser(user);
        String pinName = requireName(name);
        String pinDescription = normalizeDescription(description);
        requireCoordinates(longitude, latitude);
        ImageChange image = prepareImage(imageUrl, removeImage, file, null);
        return maps.insertPin(mapId, user.id(), pinName, pinDescription, longitude, latitude, image.url(), image.path())
                .orElseGet(() -> {
                    // 地图不可见时返回 404；可见但无写权限时返回 403，与地图改名保持一致。
                    readable(mapId, user.id());
                    throw new ApiException(HttpStatus.FORBIDDEN, "没有修改该地图的权限");
                });
    }

    public record NewPin(String name, String description, double longitude, double latitude) {}

    /** 复用单个图钉的校验和写权限。创建地图时加入同一事务。 */
    @Transactional
    public List<MapPin> createBatch(UUID mapId, List<NewPin> pins, AccountIdentity user) {
        return pins.stream().map(pin -> create(mapId, pin.name(), pin.description(), pin.longitude(), pin.latitude(),
                null, false, null, user)).toList();
    }

    /** 修改图钉时锁住旧图片引用。取消或失败不动旧文件。 */
    @Transactional
    public MapPin update(UUID mapId, UUID pinId, String name, String description, Double longitude, Double latitude,
                         String imageUrl, boolean removeImage, MultipartFile file, AccountIdentity user) {
        requireUser(user);
        String pinName = requireName(name);
        String pinDescription = normalizeDescription(description);
        requireCoordinates(longitude, latitude);
        var previous = maps.lockPinForWrite(mapId, pinId, user.id())
                .orElseThrow(() -> pinWriteDenied(mapId, pinId, user.id()));
        ImageChange image = prepareImage(imageUrl, removeImage, file, previous.path());
        return maps.updatePin(mapId, pinId, user.id(), pinName, pinDescription, longitude, latitude, image.url(), image.path())
                .orElseThrow(() -> pinWriteDenied(mapId, pinId, user.id()));
    }

    /** 删钉：删除后由数据层推进所属地图的更新时间。 */
    @Transactional
    public void delete(UUID mapId, UUID pinId, AccountIdentity user) {
        requireUser(user);
        var previous = maps.lockPinForWrite(mapId, pinId, user.id())
                .orElseThrow(() -> pinWriteDenied(mapId, pinId, user.id()));
        if (!maps.deletePin(mapId, pinId, user.id())) {
            throw pinWriteDenied(mapId, pinId, user.id());
        }
        cleanAfterCompletion(previous.path(), null);
    }

    public Resource readImage(UUID mapId, UUID pinId, AccountIdentity viewer) {
        UUID viewerId = viewer == null ? null : viewer.id();
        return files.read(maps.findPinImage(mapId, pinId, viewerId)
                .orElseThrow(() -> new ResourceNotFoundException("图钉图片不存在")));
    }

    private ApiException pinWriteDenied(UUID mapId, UUID pinId, UUID actorId) {
        readable(mapId, actorId);
        if (maps.findPin(mapId, pinId, actorId).isEmpty()) throw new ResourceNotFoundException("Pin not found");
        return new ApiException(HttpStatus.FORBIDDEN, "没有修改该图钉的权限");
    }

    private record ImageChange(String url, String path) {}

    private ImageChange prepareImage(String imageUrl, boolean removeImage, MultipartFile file, String previousPath) {
        if ((removeImage && imageUrl != null) || (file != null && (removeImage || imageUrl != null))) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "请在上传与移除图片中选择一种操作");
        }
        if (file != null) {
            var decoded = RasterImage.decode(file, "图钉图片不能超过 5MB");
            try {
                String path = files.save(decoded);
                cleanAfterCompletion(previousPath, path);
                return new ImageChange("", path);
            } finally {
                decoded.flush();
            }
        }
        if (removeImage || imageUrl != null) {
            String normalizedUrl = removeImage ? "" : normalizeImageUrl(imageUrl);
            cleanAfterCompletion(previousPath, null);
            return new ImageChange(normalizedUrl, "");
        }
        return new ImageChange(null, null);
    }

    /** 数据库提交后清旧图，回滚后清本次上传。 */
    private void cleanAfterCompletion(String oldPath, String newPath) {
        if (oldPath == null && newPath == null) return;
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override public void afterCompletion(int status) {
                if (status == STATUS_COMMITTED) files.delete(oldPath);
                else if (status == STATUS_ROLLED_BACK) files.delete(newPath);
            }
        });
    }

    private void requireUser(AccountIdentity user) {
        if (user == null) {
            throw new ApiException(HttpStatus.UNAUTHORIZED, "请先登录");
        }
    }

    private String requireName(String name) {
        String value = name == null ? "" : name.strip();
        if (value.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "图钉名称不能为空");
        }
        if (value.length() > NAME_LIMIT) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "图钉名称不能超过 " + NAME_LIMIT + " 个字符");
        }
        return value;
    }

    private String normalizeDescription(String description) {
        if (description == null) {
            return null;
        }
        String value = description.strip();
        if (value.isEmpty()) {
            return null;
        }
        if (value.length() > DESCRIPTION_LIMIT) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "图钉说明不能超过 " + DESCRIPTION_LIMIT + " 个字符");
        }
        return value;
    }

    /** 保留旧 JSON 调用方的外链写入契约。 */
    private String normalizeImageUrl(String imageUrl) {
        String value = imageUrl.strip();
        if (value.isEmpty()) {
            return "";
        }
        try {
            URI uri = URI.create(value);
            if (value.length() <= 2048 && "https".equalsIgnoreCase(uri.getScheme())
                    && uri.getHost() != null && uri.getUserInfo() == null
                    && uri.getPort() <= 65535) {
                return value;
            }
        } catch (IllegalArgumentException ignored) {
            // 无法解析的链接与不支持的地址使用同一条表单错误。
        }
        throw new ApiException(HttpStatus.BAD_REQUEST, "请输入有效的 HTTPS 图片链接");
    }

    private void requireCoordinates(Double longitude, Double latitude) {
        if (longitude == null || !Double.isFinite(longitude) || longitude < -180 || longitude > 180) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "经度需在 -180 至 180 之间");
        }
        if (latitude == null || !Double.isFinite(latitude) || latitude < -90 || latitude > 90) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "纬度需在 -90 至 90 之间");
        }
    }

    private ManagedMap readable(UUID mapId, UUID viewerId) {
        return maps.findById(mapId, viewerId)
                .orElseThrow(() -> new ResourceNotFoundException("Map not found"));
    }
}
