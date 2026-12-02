package com.guidepins.auth.mapper;

import com.guidepins.exception.ApiException;
import com.guidepins.exception.ResourceNotFoundException;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Repository;

/** 账号模块的文件适配器；仅处理服务端生成的单层文件名，不接受客户端路径。 */
@Repository
public class AvatarFileStore {
    private static final Logger LOG = LoggerFactory.getLogger(AvatarFileStore.class);
    private final Path root;

    public AvatarFileStore(@Value("${guidepins.avatar.root:./storage/avatars}") String configured) {
        Path path = Path.of(configured);
        Path base = Path.of("").toAbsolutePath();
        // 开发时从仓库根目录或 backed 启动均落在同一目录；部署建议配置绝对路径。
        if (!path.isAbsolute()) {
            for (Path cursor = base; cursor != null; cursor = cursor.getParent()) {
                if (Files.isRegularFile(cursor.resolve("backed/pom.xml")) && Files.isDirectory(cursor.resolve("frontend"))) {
                    base = cursor;
                    break;
                }
            }
        }
        root = (path.isAbsolute() ? path : base.resolve(path)).normalize().toAbsolutePath();
    }

    public String save(byte[] png) {
        String key = UUID.randomUUID() + ".png";
        try {
            Files.createDirectories(root);
            Files.write(root.resolve(key), png, StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE);
            return key;
        } catch (IOException error) {
            delete(key);
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "头像保存失败，请稍后重试");
        }
    }

    public Resource read(String key) {
        if (!valid(key) || !Files.isRegularFile(root.resolve(key), LinkOption.NOFOLLOW_LINKS)) {
            throw new ResourceNotFoundException("头像不存在");
        }
        return new FileSystemResource(root.resolve(key));
    }

    /** 清理失败只记录日志，不能让已经提交的账号更新变成失败响应。 */
    public void delete(String key) {
        if (!valid(key)) return;
        try { Files.deleteIfExists(root.resolve(key)); }
        catch (IOException error) { LOG.warn("旧头像清理失败：{}", key); }
    }

    private boolean valid(String key) {
        return key != null && key.matches("[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\\.png");
    }
}
