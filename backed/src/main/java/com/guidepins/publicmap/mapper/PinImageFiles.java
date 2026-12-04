package com.guidepins.publicmap.mapper;

import com.guidepins.exception.ApiException;
import com.guidepins.exception.ResourceNotFoundException;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.UUID;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Repository;

/** 保存经解码的地点图片。文件名由后端生成，读取只接受数据库中的文件引用。 */
@Repository
public class PinImageFiles {
    private static final Logger LOG = LoggerFactory.getLogger(PinImageFiles.class);
    private static final int MAX_SIDE = 1920;
    private static final Pattern KEY = Pattern.compile("[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\\.png");
    private final Path root;

    public PinImageFiles(@Value("${guidepins.pin-images.root:./storage/pin-images}") String configured) {
        Path path = Path.of(configured);
        Path base = Path.of("").toAbsolutePath();
        if (!path.isAbsolute()) {
            for (Path cursor = base; cursor != null; cursor = cursor.getParent()) {
                if (Files.isRegularFile(cursor.resolve("backed/pom.xml")) && Files.isDirectory(cursor.resolve("frontend"))) {
                    base = cursor;
                    break;
                }
            }
        }
        root = base.resolve(path).normalize();
    }

    public String save(BufferedImage original) {
        String key = UUID.randomUUID() + ".png";
        BufferedImage image = fit(original);
        boolean created = false;
        try {
            Files.createDirectories(root);
            try (var output = Files.newOutputStream(root.resolve(key), StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) {
                created = true;
                // 重新编码，保留图像内容和比例，去除原文件的元数据。
                if (!ImageIO.write(image, "PNG", output)) throw new IOException("PNG encoder unavailable");
            }
            return key;
        } catch (IOException error) {
            if (created) delete(key);
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "图钉图片保存失败，请稍后重试");
        } finally {
            image.flush();
        }
    }

    public Resource read(String key) {
        if (!valid(key) || !Files.isRegularFile(root.resolve(key), LinkOption.NOFOLLOW_LINKS)) {
            throw new ResourceNotFoundException("图钉图片不存在");
        }
        return new FileSystemResource(root.resolve(key));
    }

    public void delete(String key) {
        if (!valid(key)) return;
        try { Files.deleteIfExists(root.resolve(key)); }
        catch (IOException error) { LOG.warn("图钉图片清理失败：{}", key); }
    }

    private boolean valid(String key) {
        return key != null && KEY.matcher(key).matches();
    }

    private BufferedImage fit(BufferedImage source) {
        int longest = Math.max(source.getWidth(), source.getHeight());
        if (longest <= MAX_SIDE) return source;
        double ratio = (double) MAX_SIDE / longest;
        int width = Math.max(1, (int) Math.round(source.getWidth() * ratio));
        int height = Math.max(1, (int) Math.round(source.getHeight() * ratio));
        var resized = new BufferedImage(width, height, BufferedImage.TYPE_INT_ARGB);
        var graphics = resized.createGraphics();
        try {
            graphics.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BICUBIC);
            graphics.drawImage(source, 0, 0, width, height, null);
        } finally {
            graphics.dispose();
        }
        return resized;
    }
}
