package com.guidepins.offline.service;

import com.guidepins.auth.domain.AccountIdentity;
import com.guidepins.city.service.CityService;
import com.guidepins.exception.ApiException;
import com.guidepins.exception.ResourceNotFoundException;
import com.guidepins.offline.domain.OfflineSnapshot;
import com.guidepins.publicmap.mapper.PublicMapDataMapper;
import java.time.Clock;
import java.util.Set;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** 在短只读事务里取得一致快照；文件裁剪与打包在事务结束后进行。 */
@Service
public class OfflineSnapshotService {
    private static final Set<String> SUPPORTED_CITY_CODES = Set.of("320100", "320500");

    @Autowired private PublicMapDataMapper maps;
    @Autowired private CityService cities;
    @Autowired private Clock clock;

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public OfflineSnapshot read(UUID mapId, AccountIdentity viewer) {
        UUID viewerId = viewer == null ? null : viewer.id();
        var map = maps.findById(mapId, viewerId)
                .orElseThrow(() -> new ResourceNotFoundException("地图不存在或不可访问"));
        var city = cities.get(map.cityId());
        // 地图可见性先于城市判断，避免泄露不可访问的地图是否存在。
        if (!SUPPORTED_CITY_CODES.contains(city.code())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "这座城市暂不支持离线下载");
        }
        // 版本 2 的内容只包含地图和图钉，由同批构建的离线查看器读取。
        return new OfflineSnapshot(2, map.id(), map.name(), map.updatedAt(), clock.instant(), city,
                maps.findPinsByMapId(mapId, viewerId));
    }
}
