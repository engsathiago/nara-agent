#import <Cocoa/Cocoa.h>
#import <unistd.h>

@interface Fixture : NSObject <NSApplicationDelegate>
@property (strong) NSWindow *window;
@property (strong) NSTextField *input;
@end

@implementation Fixture
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(180, 180, 400, 240)
                                             styleMask:(NSWindowStyleMaskTitled | NSWindowStyleMaskClosable)
                                               backing:NSBackingStoreBuffered defer:NO];
    self.window.title = @"Nara Native Mouse Fixture";
    NSTextField *label = [NSTextField labelWithString:@"Type a phrase, then click Record"];
    label.frame = NSMakeRect(30, 155, 340, 24);
    [self.window.contentView addSubview:label];
    self.input = [[NSTextField alloc] initWithFrame:NSMakeRect(30, 110, 340, 30)];
    self.input.identifier = @"fixture-input";
    [self.window.contentView addSubview:self.input];
    NSButton *button = [NSButton buttonWithTitle:@"Record" target:self action:@selector(record:)];
    button.frame = NSMakeRect(30, 55, 120, 34);
    button.identifier = @"fixture-record";
    [self.window.contentView addSubview:button];
    [self.window makeKeyAndOrderFront:nil];
    NSString *ready = NSProcessInfo.processInfo.environment[@"NARA_FIXTURE_READY"];
    [[NSString stringWithFormat:@"%d\n", getpid()] writeToFile:ready
                                                atomically:YES encoding:NSUTF8StringEncoding error:nil];
}
- (void)record:(id)sender {
    NSString *path = NSProcessInfo.processInfo.environment[@"NARA_FIXTURE_OUT"];
    NSString *runID = NSProcessInfo.processInfo.environment[@"NARA_FIXTURE_RUN_ID"];
    NSDictionary *result = @{@"run_id": runID ?: @"unset", @"text": self.input.stringValue ?: @""};
    NSData *data = [NSJSONSerialization dataWithJSONObject:result options:NSJSONWritingSortedKeys error:nil];
    [data writeToFile:path atomically:YES];
}
@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSApplication *app = [NSApplication sharedApplication];
        Fixture *delegate = [Fixture new];
        app.delegate = delegate;
        [app run];
    }
    return 0;
}
